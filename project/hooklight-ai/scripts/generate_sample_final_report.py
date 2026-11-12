from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys


API_ROOT = Path(__file__).resolve().parents[1] / "api"
if not (API_ROOT / 'app').is_dir():
    API_ROOT = Path(__file__).resolve().parents[1]  # Docker copies app/ beside scripts/.
sys.path.insert(0, str(API_ROOT))

from app.final_report import CampaignFinalReportData, build_campaign_final_report_html, build_campaign_final_report_pdf  # noqa: E402


def main() -> None:
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[3] / "output" / "pdf" / "hooklight_informe_final_muestra.pdf"
    output.parent.mkdir(parents=True, exist_ok=True)
    now = datetime(2026, 8, 24, 18, 0, tzinfo=timezone.utc)
    data = CampaignFinalReportData(
        campaign_id="muestra-local-001", campaign_name="Piloto controlado - Empresa Demo",
        organization_name="Empresa Demo", authorized_start_at=now - timedelta(days=11),
        authorized_end_at=now - timedelta(days=4), results_close_at=now - timedelta(days=1),
        generated_at=now, participant_count=4, planned_deliveries=16, sent_deliveries=16,
        failed_deliveries=0, open_events=12, unique_openers=3, click_events=5, unique_clickers=2,
    )
    output.write_bytes(build_campaign_final_report_pdf(data))
    output.with_suffix('.html').write_text(build_campaign_final_report_html(data), encoding='utf-8')
    print(output.resolve())


if __name__ == "__main__":
    main()
