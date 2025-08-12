import re
from bs4 import BeautifulSoup

def _table_to_text(soup: BeautifulSoup) -> None:
    """Convert HTML tables to plain text using BeautifulSoup."""
    for table in soup.find_all("table"):
        lines = []
        rows = table.find_all("tr")
        header = None
        for idx, row in enumerate(rows):
            cells = [
                cell.get_text(" ", strip=True)
                for cell in row.find_all(["th", "td"])
            ]
            if not cells:
                continue
            if idx == 0 and len(cells) >= 2:
                header = " | ".join(cells[1:])
            else:
                if len(cells) >= 3:
                    case = cells[0]
                    rest = " | ".join(cells[1:])
                    lines.append(f"{case}: {rest}")
                else:
                    lines.append(" | ".join(cells))
        if header:
            lines.insert(0, header)
        table.replace_with("\n".join(lines))

def sanitize_html(text: str) -> str:
    """Convert tables to plain text and remove unsupported HTML tags."""
    soup = BeautifulSoup(text, "html.parser")
    _table_to_text(soup)
    for ul in soup.find_all("ul"):
        items = [li.get_text(" ", strip=True) for li in ul.find_all("li")]
        ul.replace_with("\n".join(f"• {item}" for item in items))
    for tag in soup.find_all(["div", "table", "tr", "td", "span", "li", "ul"]):
        tag.unwrap()
    return soup.decode_contents()

def md_to_html(text: str) -> str:
    """Convert simple Markdown bold (**text**) to sanitized HTML."""
    html = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    return sanitize_html(html)
