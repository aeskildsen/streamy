"""Start the device API: python3 -m streamy_api [--bind ADDRESS] [--port PORT]."""

import argparse

from . import actions, server, sources


def main() -> None:
    parser = argparse.ArgumentParser(description="streamy device API")
    parser.add_argument("--bind", default="0.0.0.0", help="address to listen on (default: all)")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()

    system = sources.LocalSystem()
    httpd = server.make_server((args.bind, args.port), sources.endpoints(system),
                               actions.system_actions(system.run))
    print(f"streamy API on {args.bind}:{args.port}", flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
