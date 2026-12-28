"""Create a temporary application token on the development Mac."""
import base64
import getpass
import json
import subprocess
import urllib.error
import urllib.parse
import urllib.request


def main():
    client = input("Production eBay App ID: ").strip()
    secret = getpass.getpass("Production Cert ID (hidden): ").strip()
    if not client or not secret:
        raise SystemExit("Both values are required.")
    auth = base64.b64encode(f"{client}:{secret}".encode()).decode()
    body = urllib.parse.urlencode({
        "grant_type": "client_credentials",
        "scope": "https://api.ebay.com/oauth/api_scope",
    }).encode()
    request = urllib.request.Request(
        "https://api.ebay.com/identity/v1/oauth2/token", data=body,
        headers={"Authorization": "Basic " + auth,
                 "Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            result = json.load(response)
    except urllib.error.HTTPError as error:
        raise SystemExit(f"eBay returned HTTP {error.code}. Check production credentials.") from None
    subprocess.run(["pbcopy"], input=result["access_token"].encode(), check=True)
    print(f'Token copied for {result["expires_in"] // 60} minutes of access. '
          'Paste in Rezilla settings and clear your clipboard.')


if __name__ == "__main__":
    main()
