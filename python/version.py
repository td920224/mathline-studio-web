"""Single source of release version and resource limits."""

APP_VERSION = '1.0.0'
ENGINE_BASE_VERSION = '1.4.5'
MAX_UPLOAD_BYTES = 32 * 1024 * 1024
MAX_SOURCE_PIXELS = 64_000_000
MAX_ANALYSIS_SIDE = 3200
MAX_EQUATIONS = 2_000_000_000
# A per-job memory/CPU safeguard; larger user requests remain valid targets,
# but do not cause unbounded in-memory geometric output.
MAX_RENDER_EQUATIONS = 50_000
MAX_COLORS = 4096
MAX_EXPORT_SIDE = 8192
MAX_EXPORT_PIXELS = 48_000_000

# Restrict the web fork to its documented static formats before plugin dispatch.
WEB_IMAGE_FORMATS = ('JPEG', 'PNG', 'WEBP', 'BMP')
