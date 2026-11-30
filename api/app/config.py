from pathlib import Path
from typing import List, Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_API_DIR = Path(__file__).resolve().parent.parent

#: Every image backend that can appear in ``IMAGE_BACKEND``.
#:   openrouter  - the hosted API; needs OPENROUTER_API_KEY
#:   sdxl        - stabilityai/stable-diffusion-xl-base-1.0, locally on a CUDA GPU
#:   placeholder - deterministic offline stand-in; always available, never fails
IMAGE_BACKENDS: tuple[str, ...] = ("openrouter", "sdxl", "placeholder")


class Settings(BaseSettings):
    # -- Application -----------------------------------------------------------------
    PROJECT_NAME: str = "Decalove AI Backend"
    API_PREFIX: str = "/api/v1"
    CORS_ORIGINS: List[str] = ["*"]

    #: Deployment mode. When ``True`` the API only serves images already in the asset
    #: store (MinIO / local filesystem) and never generates new ones at runtime.
    #: Story text tries alternate AI models and reports retryable errors on exhaustion.
    #: Use this for web deployments where
    #: GPU resources are unavailable or image generation costs should be avoided.
    WEB_MODE: bool = False

    # -- MongoDB ---------------------------------------------------------------------
    MONGODB_URL: str = "mongodb://root:rootpassword@localhost:27017"
    MONGODB_DB_NAME: str = "decalove_db"

    # -- MinIO -----------------------------------------------------------------------
    MINIO_ENDPOINT: str = "localhost:9000"
    MINIO_ACCESS_KEY: str = "minioadmin"
    MINIO_SECRET_KEY: str = "minioadmin"
    MINIO_SECURE: bool = False
    MINIO_BUCKET_NAME: str = "decalove-assets"

    # -- Redis & Celery --------------------------------------------------------------
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/0"
    TASK_QUEUE_BACKEND: Literal["asyncio", "celery"] = "asyncio"

    # -- Backend selection -----------------------------------------------------------
    # "auto" probes the service on startup and falls back to the offline implementation
    # with a loud warning, so the game runs with no Docker at all.
    STORAGE_BACKEND: Literal["auto", "mongo", "memory"] = "auto"
    ASSET_BACKEND: Literal["auto", "minio", "local"] = "auto"
    LOCAL_ASSET_DIR: str = "var/assets"
    STORAGE_PROBE_TIMEOUT_MS: int = 1500

    # -- OpenRouter ------------------------------------------------------------------
    # With no key the engine runs on the scripted narrator (see agents/scripted.py).
    OPENROUTER_API_KEY: str = ""
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"
    # Defaults are free OpenRouter models. They change over time -- verify at:
    #   https://openrouter.ai/models?supported_parameters=structured_outputs
    #: A model id, or ``auto`` to pick a verified model from the live free catalogue.
    OPENROUTER_MODEL: str = "nvidia/nemotron-3-ultra-550b-a55b:free"
    #: Explicit alternates, tried before discovered ones. Blank is the normal setting:
    #: the chain is then freshly shuffled from OpenRouter's live free-model catalogue.
    OPENROUTER_FALLBACK_MODELS: str = ""
    #: Discover /models and shuffle free text models into the fallback chain. Fail-open:
    #: an unreachable catalogue falls back to the hand-verified ids.
    OPENROUTER_DISCOVER_FREE_MODELS: bool = True
    OPENROUTER_MODEL_DISCOVERY_TIMEOUT_S: float = 5.0
    #: Total alternates after the primary (configured ones first, then shuffled live).
    OPENROUTER_FALLBACK_MODEL_LIMIT: int = 2
    #: Free models write a 20-step run in roughly a minute, so the per-attempt ceiling
    #: and the provider HTTP timeout are sized for that rather than for a paid model.
    WEB_AI_ATTEMPT_TIMEOUT_S: float = 120.0
    # Verify at: https://openrouter.ai/models?output_modalities=image
    OPENROUTER_IMAGE_MODEL: str = "google/gemini-3.1-flash-image"
    # Keeps the request off provider endpoints that would ignore response_format.
    OPENROUTER_REQUIRE_PARAMETERS: bool = True
    OPENROUTER_TIMEOUT_S: float = 180.0
    OPENROUTER_MAX_RETRIES: int = 2
    OPENROUTER_SITE_URL: str = ""
    OPENROUTER_APP_NAME: str = "Decalove"

    # -- Generation ------------------------------------------------------------------
    #: Hard ceiling on one run. Batches are 20 steps with a decision point placed
    #: at step 10-15 (e.g. step 14/15) to pipeline generation and eliminate perceived latency.
    STEPS_PER_BATCH: int = 20
    #: Options offered at a decision point. The validator guarantees this range: it caps
    #: an over-long list and tops up a short one rather than dropping to free text.
    MIN_CHOICES: int = 3
    MAX_CHOICES: int = 5
    TEMPERATURE: float = 0.85
    MAX_OUTPUT_TOKENS: int = 12000
    #: Free models take ~70-100s for a 20-step run. With two alternates this leaves each
    #: attempt ~118s rather than timing out all of them.
    GENERATION_TIMEOUT_S: float = 360.0
    #: PRD §24 Rule 4 — the most any single step may move a relationship axis.
    MAX_RELATIONSHIP_DELTA: int = 5
    #: Upper bound for long-polling GET /steps/next.
    NEXT_STEP_MAX_WAIT_MS: int = 10000
    #: Generate a run per branch *before* the player chooses. Costs one LLM call per
    #: branch; see docs/ARCHITECTURE.md §1.2. 0 disables.
    SPECULATIVE_PREFETCH_MAX_BRANCHES: int = 0
    #: How many recent steps are replayed into the prompt as immediate context.
    HISTORY_STEPS: int = 20
    #: Delivered steps per story arc. The arc advances through World.arcs on this
    #: cadence, which is what keeps a long save from staying in the prologue forever.
    STEPS_PER_ARC: int = 60
    #: Delivered steps the player must get through before the story may end. With five
    #: arcs at STEPS_PER_ARC=60 the final arc opens at step 240, so the ending lands
    #: roughly 60 steps into it.
    ENDING_MIN_STEPS: int = 300
    MEMORY_TOP_K: int = 6

    # -- Character intelligence --------------------------------------------------------
    #: Hybrid memory retrieval weights (PRD §5.4). Normalised at use; they are settings
    #: because they are a tuning decision against playtests, not constants.
    MEMORY_WEIGHT_SEMANTIC: float = 0.35
    MEMORY_WEIGHT_IMPORTANCE: float = 0.20
    MEMORY_WEIGHT_RECENCY: float = 0.15
    MEMORY_WEIGHT_RELATIONSHIP: float = 0.20
    MEMORY_WEIGHT_UNRESOLVED: float = 0.10
    #: Token budget for memories in one prompt (a memory is ~len(text)/4 tokens here).
    MEMORY_CONTEXT_BUDGET: int = 1200
    #: Merge duplicate memories on delivery. Never deletes; marks the loser superseded.
    MEMORY_CONSOLIDATION_ENABLED: bool = True

    #: Character knowledge: acquisition is derived from delivered steps. Turning this
    #: off simply returns the engine to world-truth-only context.
    KNOWLEDGE_ENABLED: bool = True
    #: Narrative threads derived from delivered memories and live state.
    THREAD_TRACKING_ENABLED: bool = True
    #: Evidence-based player behaviour profile, committed with the save.
    BEHAVIOR_MODELING_ENABLED: bool = True

    #: Total character budget for the assembled narrative context (output tokens are
    #: reserved by MAX_OUTPUT_TOKENS separately). Prompt builder falls back to dropping
    #: optional sections rather than failing when the budget is exceeded.
    CONTEXT_MAX_CHARS: int = 24000

    #: Quality evaluation is a second opinion, not a gate: the deterministic Validator
    #: always runs first. The default rubric is local and costs milliseconds; at most
    #: QUALITY_MAX_REPAIRS deterministic repairs are attempted and each is re-validated.
    #: The optional model judge is separate and off by default.
    QUALITY_EVALUATION_ENABLED: bool = True
    QUALITY_MIN_OVERALL: float = 0.62
    QUALITY_MAX_REPAIRS: int = 1
    #: Optional second pass as a writing judge. Runs on QUALITY_JUDGE_MODEL when set,
    #: otherwise reuses the story model. Only runs when QUALITY_EVALUATION_ENABLED is
    #: also on, is bounded, and fail-open.
    QUALITY_JUDGE_ENABLED: bool = False
    QUALITY_JUDGE_MODEL: str = "nvidia/nemotron-3.5-super-vl:free"
    QUALITY_JUDGE_TIMEOUT_S: float = 45.0
    #: One extra writer call to replace a menu whose options are paraphrases. Bounded,
    #: re-validated, and only used when quality evaluation is on and a model is present.
    QUALITY_CHOICE_REPAIR_ENABLED: bool = True
    QUALITY_CHOICE_REPAIR_TIMEOUT_S: float = 45.0

    #: One row per generation attempt: context, validator result, quality, latency, cost
    #: proxies. Diagnostic only; a trace-store outage never costs a turn.
    NARRATIVE_TRACE_ENABLED: bool = True

    # -- Images ----------------------------------------------------------------------
    #: Off by default: image models cost real money per scene.
    IMAGE_GENERATION_ENABLED: bool = False
    #: An ordered preference chain, comma-separated. The first backend that returns an
    #: image wins, so ``sdxl,openrouter`` renders on the local GPU and falls back to the
    #: hosted API when there is no GPU or the pipeline fails. A single name is a chain of
    #: one, which is how this setting behaved before. See IMAGE_BACKENDS for the names.
    IMAGE_BACKEND: str = "openrouter"
    IMAGE_WIDTH: int = 1024
    IMAGE_HEIGHT: int = 576

    # -- Visual consistency ----------------------------------------------------------
    # Making the same character look like the same person is mostly a matter of asking
    # for the same picture: identical prompt, identical starting noise, and as few
    # distinct images per character as the story can get away with.

    #: Derive each image's seed from *what it is of* -- the character or the location --
    #: rather than letting the sampler pick. Every picture of Aiko then starts from the
    #: same noise, which is the single biggest lever on whether she is recognisably one
    #: person across a playthrough. Ignored by backends with no seed control.
    IMAGE_DETERMINISTIC_SEED: bool = True
    #: Changes every derived seed at once: a new cast, same prompts. Cosmetic, but the
    #: only way to reroll a look you dislike without editing prompts.
    IMAGE_SEED_SALT: str = ""
    #: Appended to every image prompt, so backgrounds and sprites come from one art
    #: direction. Empty falls back to the world's own ``art_style``.
    IMAGE_STYLE_PROMPT: str = ""
    #: Suppressed in every image. The defaults are consistency terms, not taste: extra
    #: figures and mismatched faces are what make a cast look like different people.
    IMAGE_NEGATIVE_PROMPT: str = (
        "multiple people, crowd, extra faces, extra limbs, deformed hands, "
        "inconsistent style, watermark, signature, text, blurry, lowres"
    )
    #: Let a sprite be re-drawn for the place and hour it appears in. Off by design:
    #: the sprite is background-removed and composited over separately generated
    #: scenery, so scene context is thrown away *after* it has re-lit and re-framed the
    #: character -- which is exactly the drift this section exists to stop. Turning it on
    #: also multiplies the sprite set by every location and time of day.
    IMAGE_CHARACTER_SCENE_CONTEXT: bool = False
    #: Let the writer vary a sprite's pose (from the closed POSES set). Off keeps it to
    #: one image per character per expression, which is the smallest and steadiest set.
    IMAGE_CHARACTER_POSE_VARIANTS: bool = False
    #: Very low generation probability for new unseen images (5%); mostly generates text and reuses existing art.
    IMAGE_GENERATION_PROBABILITY: float = 0.05

    # -- SDXL local GPU settings (used when IMAGE_BACKEND includes sdxl) ------------
    SDXL_MODEL_ID: str = "stabilityai/stable-diffusion-xl-base-1.0"
    #: Local directory where the SDXL weights are stored. Relative paths resolve
    #: against the api/ directory (i.e. the repo's api/ folder).
    SDXL_MODEL_DIR: str = "models/sdxl"
    #: "cuda" is a requirement, not a preference: if CUDA is unavailable the backend
    #: fails rather than quietly rendering on the CPU, which takes minutes per image and
    #: is indistinguishable from a hang. Set "cpu" to ask for that deliberately.
    SDXL_DEVICE: str = "cuda"
    SDXL_TORCH_DTYPE: str = "float16"
    SDXL_NUM_INFERENCE_STEPS: int = 30
    SDXL_GUIDANCE_SCALE: float = 7.5
    SDXL_NEGATIVE_PROMPT: str = ""
    SDXL_ATTENTION_SLICING: bool = True
    SDXL_VAE_TILING: bool = False
    #: When True, skip HuggingFace Hub HTTP requests and load entirely from
    #: the local cache.  Requires that weights have been downloaded at least once
    #: (via ``download_model.py`` or a previous online run).
    SDXL_OFFLINE_MODE: bool = True

    # -- Embeddings ------------------------------------------------------------------
    EMBEDDING_BACKEND: Literal["hashing", "http"] = "hashing"
    EMBEDDING_BASE_URL: str = "https://api.openai.com/v1"
    EMBEDDING_API_KEY: str = ""
    EMBEDDING_MODEL: str = "text-embedding-3-small"
    EMBEDDING_DIMENSIONS: int = 256

    # -- Garbage collection ------------------------------------------------------------
    #: Delete games the player has not continued for this long. Finished stories are
    #: never collected, whatever this is set to.
    SESSION_TTL_DAYS: int = 7
    SESSION_GC_ENABLED: bool = True
    SESSION_GC_INTERVAL_MINUTES: float = 60.0
    #: Games examined per sweep, so one pass cannot stall the event loop.
    SESSION_GC_BATCH_LIMIT: int = 200

    # -- Game Editor -----------------------------------------------------------------
    #: Serve editor projects' MCP endpoints (/api/v1/editor/mcp/<token>). Each token is
    #: created and revoked by the author and reaches only the MCP tools; what an agent may
    #: change is the author's per-project choice (read / suggest / edit / full).
    EDITOR_MCP_ENABLED: bool = True

    # -- Safety ----------------------------------------------------------------------
    CONTENT_RATING: str = "teen"

    model_config = SettingsConfigDict(
        env_file=(_API_DIR / ".env", ".env"),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    @field_validator("IMAGE_BACKEND")
    @classmethod
    def _validate_image_backend(cls, value: str) -> str:
        """Reject an unknown backend at boot rather than at the first uncached scene.

        A typo used to be silent -- ``IMAGE_BACKEND=sdlx`` matched neither branch, so the
        deployment simply never produced art, hours later and with nothing in the log
        pointing at the cause.
        """
        names = [name.strip().lower() for name in value.split(",")]
        names = [name for name in names if name]
        expected = ", ".join(IMAGE_BACKENDS)
        if not names:
            raise ValueError(f"IMAGE_BACKEND is empty; expected one or more of: {expected}")
        unknown = [name for name in names if name not in IMAGE_BACKENDS]
        if unknown:
            raise ValueError(
                f"unknown image backend(s): {', '.join(unknown)}; expected one or more of: "
                f"{expected}"
            )
        # De-duplicated, first occurrence wins: the chain is a preference order.
        return ",".join(dict.fromkeys(names))

    @property
    def image_backends(self) -> tuple[str, ...]:
        """``IMAGE_BACKEND`` as the ordered chain the runtime should assemble."""
        return tuple(name for name in self.IMAGE_BACKEND.split(",") if name)

    @property
    def has_llm(self) -> bool:
        return bool(self.OPENROUTER_API_KEY.strip())


settings = Settings()
