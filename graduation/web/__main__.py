"""Run SecureDroid locally: python3 -m graduation.web (http://127.0.0.1:5056)."""

import argparse
import json
import logging
from pathlib import Path

from graduation.web import create_app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5056)
    parser.add_argument("--config", type=Path, help="Optional JSON file with Flask/server data settings")
    parser.add_argument("--security-index", type=Path,
                        help="Pinned local official-document search index (no remote retrieval)")
    parser.add_argument("--research-tools", action="store_true", default=None,
                        help="Enable local research review and provenance screens (off by default)")
    args = parser.parse_args()
    config = {"TEMPLATES_AUTO_RELOAD": True}
    if args.config:
        try:
            settings = json.loads(args.config.read_text(encoding="utf-8"))
            if not isinstance(settings, dict):
                raise ValueError("Configuration must be a JSON object")
            config.update(settings)
        except (OSError, ValueError) as error:
            parser.error(str(error))
    if args.research_tools:
        config["SENSITIVITY_RESEARCH_TOOLS"] = True
    if args.security_index:
        config["SENSITIVITY_RETRIEVAL_INDEX"] = str(args.security_index.resolve())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    create_app(config).run(host=args.host, port=args.port, debug=False, threaded=True, use_reloader=False)


if __name__ == "__main__":
    main()
