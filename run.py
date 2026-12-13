"""Start the whole system on one machine:

    Browser -> API Gateway (:8000) -> Load Balancer -> Backend-1 (:8001)
                                                    -> Backend-2 (:8002)
    Backends share one cache and talk to two SQLite databases
    (data/primary.db for writes, data/replica.db for reads).

Usage:  python run.py [--port 8000] [--backends 2] [--seed]
"""
import argparse
import threading
from pathlib import Path

from bugtracker.api import create_backend_server
from bugtracker.cache import TTLCache
from bugtracker.gateway import TokenBucketRateLimiter, create_gateway_server
from bugtracker.load_balancer import Backend, RoundRobinBalancer
from bugtracker.repository import BugRepository, Database
from bugtracker.service import BugService

ROOT = Path(__file__).parent
DEMO_BUGS = [
    ("Login fails with 500 error", "Server returns 500 when the password contains a quote", "high"),
    ("Session token not refreshed", "User is logged out every 5 minutes", "medium"),
    ("Dashboard counter shows wrong number", "Open bug counter does not update after closing", "medium"),
    ("Typo on settings page", "'Pasword' instead of 'Password'", "low"),
]


def build_service(data_dir: Path) -> BugService:
    data_dir.mkdir(parents=True, exist_ok=True)
    primary = Database(str(data_dir / "primary.db"), "primary")
    replica = Database(str(data_dir / "replica.db"), "replica")
    repo = BugRepository(primary, replica)
    repo.resync_replica()
    return BugService(repo, TTLCache(max_size=256, ttl_seconds=30))


def seed(service: BugService) -> None:
    if service.stats()["total"]:
        return
    ids = [service.create_bug(*b)["id"] for b in DEMO_BUGS]
    service.add_dependency(ids[0], ids[1])   # login bug blocks session bug
    service.add_dependency(ids[1], ids[2])


def main() -> None:
    parser = argparse.ArgumentParser(description="Bug Tracker")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000, help="gateway port")
    parser.add_argument("--backends", type=int, default=2, help="number of backend instances")
    parser.add_argument("--seed", action="store_true", help="insert demo bugs into an empty database")
    args = parser.parse_args()

    service = build_service(ROOT / "data")
    if args.seed:
        seed(service)

    servers, backends = [], []
    for i in range(args.backends):
        name, port = f"backend-{i + 1}", args.port + i + 1
        servers.append(create_backend_server(args.host, port, service, name))
        backends.append(Backend(name, args.host, port))

    balancer = RoundRobinBalancer(backends)
    balancer.start_health_checks(interval=3)
    limiter = TokenBucketRateLimiter(rate=10, capacity=30)
    gateway = create_gateway_server(
        args.host, args.port, balancer, limiter, ROOT / "static",
        extra_status=lambda: {
            "cache": service.cache.stats(),
            "databases": {"primary": service.repo.primary.path, "replica": service.repo.replica.path,
                          "replica_read_failures": service.repo.replica_failures},
        },
    )

    for s in servers:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    print(f"Backends : {', '.join(f'{b.name}@{b.port}' for b in backends)}")
    print(f"Open     : http://{args.host}:{args.port}   (Ctrl+C to stop)")
    try:
        gateway.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping...")
    finally:
        balancer.stop()
        gateway.server_close()
        for s in servers:
            s.shutdown()
            s.server_close()


if __name__ == "__main__":
    main()
