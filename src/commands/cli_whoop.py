"""WHOOP 4.0 OAuth2 and biometric sync commands.

Moved out of cli_actions.main(); each run_<flag>(args) returns True when the original block returned.
"""
from commands.cli_common import emit_json
import config
from providers.biometrics.whoop_provider import WhoopBiometricProvider
import whoop_client


def run_test_whoop(args):
    """Verifies WHOOP OAuth2 credentials and returns status."""
    try:
        if getattr(args, "whoop_client_id", None):
            config.set_env_variable("WHOOP_CLIENT_ID", args.whoop_client_id.strip())
        if getattr(args, "whoop_client_secret", None):
            config.set_env_variable("WHOOP_CLIENT_SECRET", args.whoop_client_secret.strip())
        if getattr(args, "whoop_token", None):
            config.set_env_variable("WHOOP_OAUTH_ACCESS_TOKEN", args.whoop_token.strip())
            config.set_env_variable("WHOOP_ACCESS_TOKEN", args.whoop_token.strip())

        provider = WhoopBiometricProvider()
        res = provider.test_connection()
        emit_json(res)
    except Exception as e:
        emit_json({"success": False, "valid": False, "error": str(e)})
    return True


def run_get_whoop_auth_url(args):
    """Generates the WHOOP OAuth2 authorization URL and CSRF state."""
    try:
        cid = getattr(args, "whoop_client_id", None)
        csecret = getattr(args, "whoop_client_secret", None)
        ruri = getattr(args, "whoop_redirect_uri", None)
        if cid:
            config.set_env_variable("WHOOP_CLIENT_ID", cid.strip())
        if csecret:
            config.set_env_variable("WHOOP_CLIENT_SECRET", csecret.strip())
        if ruri:
            config.set_env_variable("WHOOP_REDIRECT_URI", ruri.strip())

        auth_url, state = whoop_client.build_authorization_url(
            client_id=cid,
            redirect_uri=ruri,
        )
        emit_json({"success": True, "auth_url": auth_url, "state": state})
    except Exception as e:
        emit_json({"success": False, "error": str(e)})
    return True


def run_exchange_whoop_code(args):
    """Exchanges an authorization code for access and refresh tokens, then verifies profile."""
    try:
        cid = getattr(args, "whoop_client_id", None)
        csecret = getattr(args, "whoop_client_secret", None)
        ruri = getattr(args, "whoop_redirect_uri", None)
        token_data = whoop_client.exchange_code_for_tokens(
            code=args.exchange_whoop_code,
            client_id=cid,
            client_secret=csecret,
            redirect_uri=ruri,
        )
        client = whoop_client.WhoopClient(token=token_data.get("access_token"))
        verify_res = client.verify_credentials()
        emit_json({
            "success": True,
            "valid": verify_res.get("valid", True),
            "user_id": verify_res.get("user_id"),
            "email": verify_res.get("email"),
            "has_access_token": bool(token_data.get("access_token")),
            "has_refresh_token": bool(token_data.get("refresh_token")),
        })
    except Exception as e:
        emit_json({"success": False, "error": str(e)})
    return True


def run_sync_whoop(args):
    """Pulls recovery, cycle, sleep and profile from WHOOP Cloud API and saves to disk."""
    try:
        cid = getattr(args, "whoop_client_id", None)
        csecret = getattr(args, "whoop_client_secret", None)
        tok = getattr(args, "whoop_token", None)
        if cid:
            config.set_env_variable("WHOOP_CLIENT_ID", cid.strip())
        if csecret:
            config.set_env_variable("WHOOP_CLIENT_SECRET", csecret.strip())
        if tok:
            config.set_env_variable("WHOOP_OAUTH_ACCESS_TOKEN", tok.strip())
            config.set_env_variable("WHOOP_ACCESS_TOKEN", tok.strip())

        client = whoop_client.WhoopClient()
        if not client.is_configured():
            emit_json({"success": False, "error": "WHOOP OAuth2 client is not configured."})
            return True

        envelope = client.sync_to_disk(days=14)
        latest = envelope.get("latest", {})
        profile = envelope.get("profile", {})
        emit_json({
            "success": True,
            "day": latest.get("day"),
            "recovery_score": latest.get("recovery_score"),
            "resting_heart_rate": latest.get("resting_heart_rate"),
            "hrv_rmssd_ms": latest.get("hrv_rmssd_ms"),
            "day_strain": latest.get("day_strain"),
            "sleep_performance_pct": latest.get("sleep_performance_pct"),
            "total_sleep_hours": latest.get("total_sleep_hours"),
            "spo2_pct": latest.get("spo2_pct"),
            "skin_temp_c": latest.get("skin_temp_c"),
            "email": profile.get("email"),
            "user_id": profile.get("user_id"),
        })
    except Exception as e:
        emit_json({"success": False, "error": str(e)})
    return True


def run_login_whoop(args):
    """Terminal browser authorization flow using a temporary loopback HTTP server."""
    try:
        cid = getattr(args, "whoop_client_id", None)
        csecret = getattr(args, "whoop_client_secret", None)
        ruri = getattr(args, "whoop_redirect_uri", None)
        token_data = whoop_client.start_local_oauth_server_and_login(
            client_id=cid,
            client_secret=csecret,
            redirect_uri=ruri,
        )
        emit_json({
            "success": True,
            "has_access_token": bool(token_data.get("access_token")),
            "has_refresh_token": bool(token_data.get("refresh_token")),
        })
    except Exception as e:
        emit_json({"success": False, "error": str(e)})
    return True
