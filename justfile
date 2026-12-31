# Task runner. `just --list` for recipes.

default:
    @just --list

# as CI does; the dev tools are an optional extra
sync:
    uv sync --extra dev

# what .github/workflows/ci.yml runs
check: sync
    uv run ruff check .
    uv run ruff format --check .
    uv run pyrefly check src tests
    uv run pytest -v
    uv run --extra schema linkml-lint -c sql/graph_build/linkml-lint.yaml sql/graph_build/cfde_graph.linkml.yaml
