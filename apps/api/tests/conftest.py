import os

os.environ.setdefault("MOS_ENV", "test")
os.environ.setdefault("MOS_BOOTSTRAP_OWNER_EMAIL", "owner@matrix.in")
os.environ.setdefault("MOS_OIDC_CLIENT_ID", "test-client.apps.googleusercontent.com")
os.environ.setdefault("MOS_OIDC_ALLOWED_DOMAINS", '["matrix.in","etravelsim.com"]')
