//! pmcgrep: scan PMC passage text shards (TSV: pmcid \t passage_index \t section \t text,
//! one passage per line) with a regex battery or a case-insensitive name dictionary,
//! and optionally build/query a tantivy index over the same shards.
//!
//!   pmcgrep regex  <patterns.txt> (--count | --out hits.tsv) <shard.tsv>...
//!   pmcgrep dict   <names.txt>    (--count | --out hits.tsv) <shard.tsv>...
//!   pmcgrep index-build <index_dir> <shard.tsv>...
//!   pmcgrep index-query <index_dir> <tantivy query>        e.g. '"common fund data ecosystem"'
//!   pmcgrep index-regex <index_dir> <term regex>           e.g. 'gse[0-9]+' (lowercased tokens)
//!
//! Hits are TSV: pmcid, passage_index, section, pattern, match, snippet (±60 bytes).
//! Load them with DuckDB: read_csv('hits.tsv', delim='\t', header=false, quote='').

use aho_corasick::{AhoCorasick, MatchKind};
use rayon::prelude::*;
use regex::bytes::{Regex, RegexSet};
use std::fs::File;
use std::io::{BufWriter, Write};
use std::sync::Mutex;
use std::time::Instant;

const CHUNK: usize = 32 << 20;

/// Split mmapped shards into ~32 MB newline-aligned chunks for rayon.
fn chunks(maps: &[memmap2::Mmap]) -> Vec<&[u8]> {
    let mut out = Vec::new();
    for m in maps {
        let b: &[u8] = m;
        let mut s = 0;
        while s < b.len() {
            let mut e = (s + CHUNK).min(b.len());
            while e < b.len() && b[e - 1] != b'\n' {
                e += 1;
            }
            out.push(&b[s..e]);
            s = e;
        }
    }
    out
}

/// (pmcid, passage_index, section, text) of one TSV line.
fn fields(line: &[u8]) -> Option<(&[u8], &[u8], &[u8], &[u8])> {
    let mut it = line.splitn(4, |&c| c == b'\t');
    Some((it.next()?, it.next()?, it.next()?, it.next()?))
}

fn snippet(t: &[u8], s: usize, e: usize) -> &[u8] {
    let (mut a, mut b) = (s.saturating_sub(60), (e + 60).min(t.len()));
    while a > 0 && (t[a] & 0xC0) == 0x80 {
        a -= 1; // don't start mid UTF-8 char
    }
    while b < t.len() && (t[b] & 0xC0) == 0x80 {
        b += 1;
    }
    &t[a..b]
}

fn is_word(c: u8) -> bool {
    c.is_ascii_alphanumeric() || c == b'_' // RE2/DuckDB \b is ASCII
}

struct Tally {
    occ: Vec<u64>,      // occurrences per pattern
    passages: Vec<u64>, // passages per pattern
    any: u64,           // passages with any hit
    lines: u64,
    bytes: u64,
}

impl Tally {
    fn new(n: usize) -> Self {
        Tally { occ: vec![0; n], passages: vec![0; n], any: 0, lines: 0, bytes: 0 }
    }
    fn add(mut self, o: Tally) -> Tally {
        for i in 0..self.occ.len() {
            self.occ[i] += o.occ[i];
            self.passages[i] += o.passages[i];
        }
        self.any += o.any;
        self.lines += o.lines;
        self.bytes += o.bytes;
        self
    }
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let t0 = Instant::now();
    match args.get(1).map(String::as_str) {
        Some("regex") | Some("dict") => scan(&args),
        Some("index-build") => index_build(&args[2], &args[3..]),
        Some("index-query") | Some("index-regex") => index_query(&args[1], &args[2], &args[3]),
        _ => {
            eprintln!("usage: see src/main.rs header");
            std::process::exit(2)
        }
    }
    eprintln!("elapsed {:.2}s", t0.elapsed().as_secs_f64());
}

fn scan(args: &[String]) {
    let mode = args[1].as_str();
    let pats: Vec<String> = std::fs::read_to_string(&args[2])
        .unwrap()
        .lines()
        .filter(|l| !l.is_empty())
        .map(String::from)
        .collect();
    let (out_path, files) = match args[3].as_str() {
        "--count" => (None, &args[4..]),
        "--out" => (Some(args[4].clone()), &args[5..]),
        _ => panic!("need --count or --out FILE"),
    };
    let maps: Vec<memmap2::Mmap> =
        files.iter().map(|f| unsafe { memmap2::Mmap::map(&File::open(f).unwrap()).unwrap() }).collect();
    let out = out_path.map(|p| Mutex::new(BufWriter::with_capacity(1 << 24, File::create(p).unwrap())));
    let n = pats.len();

    // Compile once; both matchers are Sync and shared across rayon workers.
    let set = (mode == "regex").then(|| RegexSet::new(&pats).unwrap());
    let res: Vec<Regex> = if mode == "regex" { pats.iter().map(|p| Regex::new(p).unwrap()).collect() } else { vec![] };
    let ac = (mode == "dict").then(|| {
        AhoCorasick::builder().ascii_case_insensitive(true).match_kind(MatchKind::Standard).build(&pats).unwrap()
    });

    let tally = chunks(&maps)
        .par_iter()
        .map(|chunk| {
            let mut t = Tally::new(n);
            let mut buf: Vec<u8> = Vec::new();
            let mut seen = vec![false; n];
            for line in chunk.split(|&c| c == b'\n').filter(|l| !l.is_empty()) {
                t.lines += 1;
                t.bytes += line.len() as u64 + 1;
                let Some((pmcid, pidx, sec, text)) = fields(line) else { continue };
                let mut hits: Vec<(usize, usize, usize)> = Vec::new();
                if let Some(set) = &set {
                    for i in set.matches(text).iter() {
                        hits.extend(res[i].find_iter(text).map(|m| (i, m.start(), m.end())));
                    }
                } else if let Some(ac) = &ac {
                    for m in ac.find_overlapping_iter(text) {
                        let (s, e) = (m.start(), m.end());
                        if (s == 0 || !is_word(text[s - 1])) && (e == text.len() || !is_word(text[e])) {
                            hits.push((m.pattern().as_usize(), s, e));
                        }
                    }
                }
                if hits.is_empty() {
                    continue;
                }
                t.any += 1;
                seen.iter_mut().for_each(|x| *x = false);
                for &(i, s, e) in &hits {
                    t.occ[i] += 1;
                    if !seen[i] {
                        seen[i] = true;
                        t.passages[i] += 1;
                    }
                    if out.is_some() {
                        for part in [pmcid, b"\t", pidx, b"\t", sec, b"\t", pats[i].as_bytes(), b"\t", &text[s..e], b"\t", snippet(text, s, e), b"\n"] {
                            buf.extend_from_slice(part);
                        }
                    }
                }
            }
            if let Some(o) = &out {
                o.lock().unwrap().write_all(&buf).unwrap();
            }
            t
        })
        .reduce(|| Tally::new(n), Tally::add);
    if let Some(o) = out {
        o.into_inner().unwrap().flush().unwrap();
    }
    println!("pattern\toccurrences\tpassages");
    for i in 0..n {
        println!("{}\t{}\t{}", pats[i], tally.occ[i], tally.passages[i]);
    }
    println!("ANY\t-\t{}", tally.any);
    eprintln!("lines {} bytes {}", tally.lines, tally.bytes);
}

fn index_build(dir: &str, files: &[String]) {
    use tantivy::schema::*;
    let mut sb = Schema::builder();
    let pmcid = sb.add_text_field("pmcid", STRING | STORED);
    let pidx = sb.add_u64_field("pidx", STORED);
    let sec = sb.add_text_field("section", STRING | STORED);
    let text = sb.add_text_field("text", TEXT); // positions on -> phrase queries; text not stored
    let schema = sb.build();
    std::fs::create_dir_all(dir).unwrap();
    let index = tantivy::Index::create_in_dir(dir, schema).unwrap();
    let writer: tantivy::IndexWriter = index.writer_with_num_threads(16, 16 << 30).unwrap();
    let maps: Vec<memmap2::Mmap> =
        files.iter().map(|f| unsafe { memmap2::Mmap::map(&File::open(f).unwrap()).unwrap() }).collect();
    chunks(&maps).par_iter().for_each(|chunk| {
        for line in chunk.split(|&c| c == b'\n').filter(|l| !l.is_empty()) {
            let Some((p, i, s, t)) = fields(line) else { continue };
            let s8 = |b: &[u8]| String::from_utf8_lossy(b).into_owned();
            let mut d = TantivyDocument::default();
            d.add_text(pmcid, s8(p));
            d.add_u64(pidx, s8(i).parse().unwrap_or(0));
            d.add_text(sec, s8(s));
            d.add_text(text, s8(t));
            writer.add_document(d).unwrap();
        }
    });
    let mut writer = writer;
    writer.commit().unwrap();
    writer.wait_merging_threads().unwrap();
}

fn index_query(kind: &str, dir: &str, q: &str) {
    use tantivy::collector::{Count, TopDocs};
    use tantivy::schema::Value;
    let t = Instant::now();
    let index = tantivy::Index::open_in_dir(dir).unwrap();
    let schema = index.schema();
    let text = schema.get_field("text").unwrap();
    let pmcid = schema.get_field("pmcid").unwrap();
    let searcher = index.reader().unwrap().searcher();
    eprintln!("open {:.3}s", t.elapsed().as_secs_f64());
    let t = Instant::now();
    let query: Box<dyn tantivy::query::Query> = if kind == "index-regex" {
        Box::new(tantivy::query::RegexQuery::from_pattern(q, text).unwrap())
    } else {
        tantivy::query::QueryParser::for_index(&index, vec![text]).parse_query(q).unwrap()
    };
    let (n, top) = searcher.search(&query, &(Count, TopDocs::with_limit(5).order_by_score())).unwrap();
    eprintln!("query {:.3}s", t.elapsed().as_secs_f64());
    println!("passages\t{n}");
    for (_, addr) in top {
        let d: tantivy::TantivyDocument = searcher.doc(addr).unwrap();
        println!("{}", d.get_first(pmcid).and_then(|v| v.as_str()).unwrap_or(""));
    }
}
