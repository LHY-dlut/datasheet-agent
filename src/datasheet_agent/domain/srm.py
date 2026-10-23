from datasheet_agent.domain.models import SRMSource


def merge_srm_sources(existing: list[SRMSource], incoming: list[SRMSource]) -> list[SRMSource]:
    """Keep the latest snapshot per SRM source without dropping other suppliers."""
    sources = {source.identity: source for source in existing}
    for source in incoming:
        previous = sources.get(source.identity)
        if previous is None or source.fetched_at >= previous.fetched_at:
            sources[source.identity] = source
    return list(sources.values())
