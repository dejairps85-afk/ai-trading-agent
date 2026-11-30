"""Explicit review entry point for capture-derived research samples."""
from .research_capture_gate import screen_capture
from .research_samples import prepare_samples


def review_capture_samples(report, rows, **split_options):
    gate = screen_capture(report)
    if not gate["eligible_for_review"]:
        return dict(gate, status="capture_rejected", partitions=None)
    def verified_rows():
        for row in rows:
            for field in ("capture_sha256", "template_sha256"):
                if row.get(field) != report[field]:
                    raise ValueError("Sample provenance mismatch: " + field)
            yield row
    partitions = prepare_samples(verified_rows(), **split_options)
    return dict(gate, status="samples_prepared_for_review",
                partitions=partitions)
