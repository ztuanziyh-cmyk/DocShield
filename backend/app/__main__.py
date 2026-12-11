import argparse
from pathlib import Path

import pikepdf

from app.workflow import DECISIONS, audit, read_json, readable_report, review_finding, sanitize


def main() -> int:
    parser = argparse.ArgumentParser(prog="docshield", description="Audit and reconstruct local PDF documents.")
    commands = parser.add_subparsers(dest="command", required=True)
    scan = commands.add_parser("analyze", help="Collect three views and write an audit report.")
    scan.add_argument("pdf", type=Path)
    scan.add_argument("--output", "-o", required=True, type=Path)
    scan.add_argument("--dpi", type=int, default=200)
    report = commands.add_parser("report", help="Print the readable report from an analysis directory.")
    report.add_argument("analysis", type=Path)
    review = commands.add_parser("review", help="Record or revise a decision on one finding.")
    review.add_argument("analysis", type=Path)
    review.add_argument("finding")
    review.add_argument("decision", choices=sorted(DECISIONS))
    review.add_argument("--note", default="")
    cleanup = commands.add_parser("sanitize", help="Export, verify and reanalyze a new flattened PDF.")
    cleanup.add_argument("pdf", type=Path)
    cleanup.add_argument("--analysis", required=True, type=Path)
    cleanup.add_argument("--output", "-o", required=True, type=Path)
    args = parser.parse_args()

    try:
        if args.command == "analyze":
            result = audit(args.pdf, args.output, args.dpi)
            print(f"{len(result['pages'])} pages and {len(result['findings'])} findings in {args.output}")
        elif args.command == "report":
            print(readable_report(read_json(args.analysis / "report.json")), end="")
        elif args.command == "review":
            review_finding(args.analysis, args.finding, args.decision, args.note)
            print(f"Saved {args.decision} for {args.finding}.")
        else:
            result = sanitize(args.pdf, args.analysis, args.output)
            print(f"Verified and reanalyzed {result['verification']['pages']} flattened pages in {args.output}")
    except (ValueError, OSError, RuntimeError, pikepdf.PdfError) as exc:
        parser.exit(1, f"docshield: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
