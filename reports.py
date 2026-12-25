"""CSV and PDF exports. Complaint text is already masked by cases.load_cases."""

from datetime import datetime
from textwrap import shorten

from fpdf import FPDF, FontFace

from cases import duration, summary, ticket_code


INK, MUTE, PLUM = (29, 26, 36), (93, 86, 107), (70, 48, 127)
LISTED = 25   # complaints listed in the PDF


def safe_cell(value):
    """Stop spreadsheet programs from running complaint text as a formula."""
    return "'" + value if isinstance(value, str) and value.lstrip()[:1] in ("=", "+", "-", "@") else value


def to_csv(table):
    # utf-8-sig so that Excel shows special letters correctly
    return table.map(safe_cell).to_csv(index=False).encode("utf-8-sig")


def plain(text):
    """The PDF's built-in font only knows Western European letters."""
    text = str(text).replace("\u2022", "*").replace("\u2019", "'").replace("\u2014", "-").replace("\u2013", "-")
    return text.encode("latin-1", "replace").decode("latin-1")


class Report(FPDF):
    def footer(self):
        self.set_y(-12)
        self.set_font("Helvetica", size=8)
        self.set_text_color(*MUTE)
        self.cell(0, 5, f"ResolveIQ. Page {self.page_no()} of {{nb}}", align="C")

    def heading(self, text):
        self.ln(5)
        self.set_font("Helvetica", "B", 13)
        self.set_text_color(*PLUM)
        self.cell(0, 8, plain(text), new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(*INK)
        self.set_font("Helvetica", size=9)

    def grid(self, rows, widths):
        with self.table(col_widths=widths, line_height=5.5, text_align="LEFT", borders_layout="HORIZONTAL_LINES",
                        headings_style=FontFace(emphasis="BOLD", color=INK)) as table:
            for row in rows:
                table.row([plain(value) for value in row])


def to_pdf(cases, department_of, period):
    """The report as bytes. `department_of` gives the short department name of a row (a dict)."""
    numbers = summary(cases)
    pdf = Report()
    pdf.set_title("ResolveIQ complaint report")
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 20)
    pdf.set_text_color(*INK)
    pdf.cell(0, 10, "Complaint report", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=10)
    pdf.set_text_color(*MUTE)
    pdf.cell(0, 6, plain(f"{period}. Created {datetime.now():%d %B %Y, %H:%M}."), new_x="LMARGIN", new_y="NEXT")

    def share(value):
        return "No data yet" if value is None else f"{value:.0%}"

    pdf.heading("Summary")
    pdf.grid([
        ("Measure", "Value"),
        ("Complaints received", numbers["total"]),
        ("High priority", numbers["high"]),
        ("Routed automatically", f"{numbers['auto']} ({share(numbers['auto'] / len(cases) if len(cases) else None)})"),
        ("Waiting for review", numbers["review"]),
        ("Resolved", numbers["resolved"]),
        ("Average time to resolve",
         "No data yet" if numbers["resolution_minutes"] is None else duration(numbers["resolution_minutes"])),
        ("Overdue now", numbers["overdue"]),
        ("Response target met", share(numbers["target_met"])),
    ], (2, 1))

    rows = cases.astype(object).where(cases.notna(), None).to_dict("records")
    for row in rows:
        row["department"] = department_of(row)
    if rows:
        pdf.heading("By department")
        for row in rows:   # a suggestion is not a decision
            row["group"] = "Not decided yet" if row["department"].endswith("(suggested)") else row["department"]
        names = sorted({row["group"] for row in rows}, key=lambda n: -sum(r["group"] == n for r in rows))
        pdf.grid([("Department", "Received", "High priority", "Resolved", "Overdue")] + [
            (name, len(own), sum(r["priority"] == "High" for r in own),
             sum(r["resolved_at"] is not None for r in own), sum(r["overdue"] for r in own))
            for name in names for own in [[r for r in rows if r["group"] == name]]], (3, 1, 1, 1, 1))

        first = sorted(rows, key=lambda r: (not r["overdue"], r["priority"] != "High", -r["id"]))[:LISTED]
        pdf.heading("Complaints" if len(rows) <= LISTED
                    else f"{LISTED} of {len(rows)} complaints, overdue and high priority first")
        pdf.grid([("ID", "Complaint", "Department", "Priority", "Status")] + [
            (ticket_code(r["id"]), shorten(r["complaint"], 140, placeholder="..."), r["department"], r["priority"],
             r["case_status"] + (" (overdue)" if r["overdue"] else "")) for r in first], (1.1, 5, 2, 1, 1.4))
    pdf.ln(4)
    pdf.set_text_color(*MUTE)
    pdf.set_font("Helvetica", size=8)
    pdf.multi_cell(0, 4, "Response targets are demonstration values, not commitments of any bank. "
                         "Sensitive numbers in complaint text are hidden.")
    return bytes(pdf.output())
