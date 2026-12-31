from pathlib import Path
import markdown

md_text = Path("capstone_report.md").read_text(encoding="utf-8")
body_html = markdown.markdown(
    md_text,
    extensions=["tables", "fenced_code"],
)

page_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Capstone Report - Clustering</title>
  <style>
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      line-height: 1.6;
      color: #243b53;
      max-width: 900px;
      margin: 2rem auto;
      padding: 0 1.25rem;
      background: #ffffff;
    }}
    h1, h2, h3 {{ color: #344955; line-height: 1.3; margin-top: 1.8rem; }}
    h1 {{ border-bottom: 1px solid #d9e2ec; padding-bottom: 0.4rem; }}
    h2 {{ border-bottom: 1px solid #eef2f6; padding-bottom: 0.25rem; }}
    code {{ background: #f0f4f8; padding: 0.12rem 0.3rem; border-radius: 3px; font-size: 0.9em; }}
    pre {{ background: #f0f4f8; padding: 0.9rem; border-radius: 4px; overflow-x: auto; }}
    pre code {{ background: none; padding: 0; }}
    table {{ border-collapse: collapse; width: 100%; margin: 1rem 0; font-size: 0.92rem; display: block; overflow-x: auto; }}
    th, td {{ border: 1px solid #d9e2ec; padding: 0.45rem 0.65rem; text-align: left; }}
    th {{ background: #f0f4f8; color: #344955; }}
    img {{ max-width: 100%; height: auto; margin: 1rem 0; border: 1px solid #eef2f6; }}
    a {{ color: #4a6572; }}
  </style>
</head>
<body>
{body_html}
</body>
</html>
"""

out_path = Path("docs/index.html")
out_path.parent.mkdir(parents=True, exist_ok=True)
out_path.write_text(page_html, encoding="utf-8")
print(f"Wrote {out_path}")