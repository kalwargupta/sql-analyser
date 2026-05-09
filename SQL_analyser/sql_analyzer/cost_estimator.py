"""
BigQuery Cost Estimator: Uses the BQ dry-run API to estimate bytes processed and cost.
"""
import re
from dataclasses import dataclass
from typing import Optional
import config


@dataclass
class CostEstimate:
    bytes_processed: int = 0
    bytes_processed_human: str = "N/A"
    estimated_cost_usd: float = 0.0
    estimated_cost_display: str = "$0.00"
    cache_hit: bool = False
    error: Optional[str] = None
    billing_tier: str = "on-demand"
    slots_used: Optional[int] = None
    note: str = ""


def _human_bytes(b: int) -> str:
    if b < 1024:
        return f"{b} B"
    elif b < 1024 ** 2:
        return f"{b / 1024:.1f} KB"
    elif b < 1024 ** 3:
        return f"{b / 1024 ** 2:.1f} MB"
    elif b < 1024 ** 4:
        return f"{b / 1024 ** 3:.2f} GB"
    return f"{b / 1024 ** 4:.3f} TB"


class BQCostEstimator:
    def __init__(self, project_id: Optional[str] = None):
        self.project_id = project_id or config.GCP_PROJECT_ID
        self._client = None

    def _get_client(self):
        if self._client is None:
            try:
                from google.cloud import bigquery
                self._client = bigquery.Client(project=self.project_id)
            except Exception as e:
                raise RuntimeError(f"Failed to create BigQuery client: {e}")
        return self._client

    def estimate(self, sql: str, project_id: Optional[str] = None) -> dict:
        pid = project_id or self.project_id
        if not pid:
            est = self._mock_estimate(sql)
        else:
            est = self._dry_run(sql, pid)
        return self._to_dict(est)

    def _dry_run(self, sql: str, project_id: str) -> CostEstimate:
        try:
            from google.cloud import bigquery
            client = self._get_client()
            job_config = bigquery.QueryJobConfig(
                dry_run=True,
                use_query_cache=False,
                maximum_bytes_billed=config.BQ_MAX_BYTES_BILLED,
            )
            job = client.query(sql, job_config=job_config, location=config.BQ_LOCATION)
            bytes_proc = job.total_bytes_processed or 0
            cost = (bytes_proc / (1024 ** 4)) * config.COST_PER_TB
            return CostEstimate(
                bytes_processed=bytes_proc,
                bytes_processed_human=_human_bytes(bytes_proc),
                estimated_cost_usd=round(cost, 6),
                estimated_cost_display=f"${cost:.4f}" if cost < 0.01 else f"${cost:.2f}",
                cache_hit=False,
                billing_tier="on-demand",
                note=f"Dry-run against project: {project_id}. On-demand rate: ${config.COST_PER_TB}/TB.",
            )
        except ImportError:
            return self._mock_estimate(sql, error="google-cloud-bigquery not installed")
        except Exception as e:
            return CostEstimate(error=str(e), note="Dry-run failed. Check credentials and project ID.")

    def _mock_estimate(self, sql: str, error: Optional[str] = None) -> CostEstimate:
        """Heuristic estimate when BQ client is unavailable."""
        token_count = len(sql.split())
        join_count = len(re.findall(r"\bJOIN\b", sql, re.IGNORECASE))
        star = 1 if re.search(r"\bSELECT\s+\*", sql, re.IGNORECASE) else 0

        # Very rough heuristic: base 500 MB + per-join 200 MB + star multiplier
        mock_bytes = int((500 + join_count * 200 + star * 300 + token_count * 0.5) * 1024 ** 2)
        cost = (mock_bytes / 1024 ** 4) * config.COST_PER_TB

        return CostEstimate(
            bytes_processed=mock_bytes,
            bytes_processed_human=_human_bytes(mock_bytes),
            estimated_cost_usd=round(cost, 6),
            estimated_cost_display=f"${cost:.4f}" if cost < 0.01 else f"${cost:.2f}",
            error=error,
            note=(
                "⚠️ Estimated (no GCP credentials configured). "
                "Set GCP_PROJECT_ID and GOOGLE_APPLICATION_CREDENTIALS in .env for real dry-run."
            ),
        )

    def _to_dict(self, est: CostEstimate) -> dict:
        return {
            "bytes_processed": est.bytes_processed,
            "bytes_processed_human": est.bytes_processed_human,
            "estimated_cost_usd": est.estimated_cost_usd,
            "estimated_cost_display": est.estimated_cost_display,
            "cache_hit": est.cache_hit,
            "billing_tier": est.billing_tier,
            "slots_used": est.slots_used,
            "error": est.error,
            "note": est.note,
        }
