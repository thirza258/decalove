"""Provider adapters for the three independent domains: LLM, TTS and images.

Every adapter talks HTTP through ``engine.netguard`` and nothing else, so privacy mode,
configured endpoints, TLS and budgets are enforced in one place.
"""
