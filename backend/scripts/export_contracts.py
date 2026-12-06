import argparse
import json
from pathlib import Path

from app.api.application import create_app
from app.api.contracts import event_schema


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--check", action="store_true", help="只读检查生成契约是否与源码一致")
    args = parser.parse_args()
    if not args.check:
        args.output.mkdir(parents=True, exist_ok=True)
    app = create_app(None, None, lambda: False)
    for name, data in [("openapi.json", app.openapi()), ("events.schema.json", event_schema())]:
        path = args.output / name
        if args.check:
            if not path.is_file() or json.loads(path.read_text(encoding="utf-8")) != data:
                raise SystemExit("生成契约未同步：" + name)
        else:
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("HTTP/WS contracts match source." if args.check else "Exported HTTP and WS contracts; no database connection.")


if __name__ == "__main__":
    main()
