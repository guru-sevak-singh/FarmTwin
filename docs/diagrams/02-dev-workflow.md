# 2. How we work

Two loops: **OpenSpec** decides *what* to build, and **Git + GitHub** decide *how it
reaches production*. No code is written without an approved OpenSpec change, and
nothing reaches `main` without a pull request and green CI.

## From idea to production

```mermaid
flowchart TD
    Idea["Idea"] --> Explore["/openspec-explore<br/>think it through, no code"]
    Explore --> Propose["/openspec-propose<br/>proposal, design, specs, tasks"]
    Propose --> Review{"You review<br/>and approve?"}
    Review -- "changes needed" --> Update["/openspec-update-change"]
    Update --> Review
    Review -- "approved" --> Branch["git switch -c feat/&lt;change&gt;"]
    Branch --> Apply["/openspec-apply-change<br/>implement task by task<br/>+ update docs/diagrams"]
    Apply --> PR["Push branch, open pull request"]
    PR --> CI{"CI green?"}
    CI -- "red" --> Fix["Fix on the same branch, push again"]
    Fix --> CI
    CI -- "green" --> Merge["Squash and merge into main"]
    Merge --> Deploy["Render redeploys<br/>(if backend/ changed)"]
    Merge --> Archive["/openspec-archive-change<br/>specs become the source of truth<br/>diagrams checked against the code"]
```

## What happens on GitHub

```mermaid
sequenceDiagram
    autonumber
    actor You
    participant PC as Your PC (git)
    participant GH as GitHub
    participant CI as GitHub Actions (CI)
    participant R as Render

    You->>PC: git switch -c feat/something
    You->>PC: commit changes
    PC->>GH: git push -u origin feat/something
    You->>GH: open pull request into main
    GH->>CI: run "Backend: lint and tests"
    GH->>CI: run "OpenSpec: validate"
    CI-->>GH: both checks pass
    Note over GH: Ruleset "Protect main" lets<br/>the Merge button work only now
    You->>GH: Squash and merge
    GH->>GH: delete feature branch
    GH->>R: main changed in backend/
    R->>R: build, run migrations, start
    You->>PC: git switch main, git pull, git branch -D feat/something
```

## What CI checks

```mermaid
flowchart LR
    subgraph Job1["Backend: lint and tests"]
        direction TB
        S1["Start throwaway<br/>PostGIS database"] --> S2["uv sync --frozen"]
        S2 --> S3["ruff check"] --> S4["ruff format --check"]
        S4 --> S5["pytest -m 'not slow'<br/>(133 tests)"]
    end
    subgraph Job2["OpenSpec: validate"]
        direction TB
        O1["openspec validate<br/>--all --strict"]
    end
```

## Rules on `main` (ruleset "Protect main")

| Rule | Why |
|---|---|
| Pull request required (0 approvals) | Every change is recorded and reviewable; you're the only reviewer |
| Both CI checks must pass, branch up to date | Broken code can't reach production |
| Squash merge only, linear history | One clean commit per PR on `main` |
| No force pushes, no deletion | History can't be rewritten |
