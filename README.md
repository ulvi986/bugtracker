# Bug Tracker

A program for reporting and following bugs in software, written in **Python 3.10+ with the standard library only** (no `pip install` needed).

## Features
- Add a bug with a title, description and priority (low / medium / high)
- Change status: Open → In Progress → Closed (a closed bug can be reopened)
- Filter by status and/or priority
- Counters of Open / In Progress / Closed / Total bugs
- **ML triage**: Naive Bayes says whether a report is a *real bug* or *not a bug*, suggests a priority, and TF-IDF finds possible duplicates. The model learns from the "real bug / not a bug" buttons.
- **Graph**: "bug A blocks bug B" dependencies, cycle detection (DFS), recommended fix order (Kahn's topological sort), and a rule that blocks closing a bug while its blockers are open.

## Architecture
```
Browser ─► API Gateway :8000 ─► Load Balancer ─► Backend-1 :8001 ─┐   shared LRU/TTL cache
           (rate limit,         (round robin,    Backend-2 :8002 ─┤
            request id)          health checks)                   ├─► DB1 primary.db (writes)
                                                                  └─► DB2 replica.db (reads)
```

| Module | Role |
|---|---|
| `bugtracker/models.py` | Bug entity, enums, validation, domain errors |
| `bugtracker/repository.py` | Two SQLite databases: primary (writes) + replica (reads), replication |
| `bugtracker/cache.py` | LRU + TTL cache (cache-aside) |
| `bugtracker/service.py` | Business logic |
| `bugtracker/ml.py`, `ml_seed.py` | Naive Bayes, TF-IDF duplicates, training data |
| `bugtracker/graph.py` | DFS, BFS, topological sort |
| `bugtracker/api.py` | REST API of one backend |
| `bugtracker/load_balancer.py` | Round robin + health checks + retry |
| `bugtracker/gateway.py` | API gateway: rate limiting, routing, static files |
| `run.py` | Starts everything |
| `static/` | Web frontend |

## Run
```bash
python run.py --seed        # open http://127.0.0.1:8000  (--seed adds 4 demo bugs)
python run.py --backends 3  # more backend instances
```

## Tests
```bash
python -m unittest discover -s tests -t .
```

## Documentation
- `docs/requirements.pdf`: business requirements, user stories, system design, API, ML and graph algorithms, testing, Git workflow and the AI usage report.
- To rebuild the PDF from `docs/requirements.html` (Windows):
  `"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" --headless --no-pdf-header-footer --print-to-pdf=docs\requirements.pdf docs\requirements.html`

## Git workflow
`main` is protected. Every member works in their own `feature/...` branch, then opens a pull request that another member reviews. See section 12 of the requirements document.
