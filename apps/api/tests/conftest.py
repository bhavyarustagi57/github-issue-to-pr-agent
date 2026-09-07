from app.core.config import Settings

# Unit/integration tests own their settings explicitly. Never load an ignored live
# provider configuration while collecting deterministic tests.
Settings.model_config["env_file"] = None
