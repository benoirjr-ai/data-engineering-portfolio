"""Build the expected SFTP filename for a processing date."""

from datetime import date

def daily_sales_filename(processing_date: date) -> str:
      """Return the sales CSV filename for the given processing date."""
      return f"sales_{processing_date.isoformat()}.csv"