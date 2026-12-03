"""GitHub transport for immutable test reports and archive manifests."""

import base64
import json
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request


class GitHubError(RuntimeError):
    def __init__(self, status, headers=None):
        super().__init__(f"GitHub HTTP {status}" if status else "GitHub ağ isteği başarısız")
        self.status = status
        self.headers = headers or {}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        return None


def kaggle_secret(name):
    try:
        from kaggle_secrets import UserSecretsClient
        from kaggle_web_client import BackendError, CredentialError
    except ImportError:
        return None
    try:
        return UserSecretsClient().get_secret(name)
    except (BackendError, CredentialError):
        return None


class GitHub:
    def __init__(self, repository, token):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9._-]+", repository) or repository.split("/")[1] in {".", ".."}:
            raise ValueError("GitHub deposunu sahip/depo biçiminde belirt")
        self.repository = repository.lower()
        self.base = f"https://api.github.com/repos/{repository}"
        self.opener = build_opener(NoRedirect())
        self.headers = {
            "User-Agent": "bilge-kaggle",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2026-03-10",
        }

    def _request(self, request):
        try:
            with self.opener.open(request, timeout=30) as response:
                return response.read()
        except HTTPError as error:
            raise GitHubError(error.code, error.headers) from None
        except (URLError, TimeoutError):
            raise GitHubError(None) from None

    def request(self, path, body=None, *, method="GET", accept="application/vnd.github+json"):
        headers = {**self.headers, "Accept": accept}
        if body is not None:
            headers["Content-Type"] = "application/json"
        return self._request(Request(self.base + path, data=body, headers=headers, method=method))

    def json(self, path, payload=None, *, method="GET", missing_ok=False):
        try:
            body = json.dumps(payload).encode("utf-8") if payload is not None else None
            return json.loads(self.request(path, body, method=method))
        except GitHubError as error:
            if missing_ok and error.status == 404:
                return None
            raise

    def read_file(self, path, branch):
        endpoint = f"/contents/{quote(path)}?{urlencode({'ref': branch})}"
        result = self.json(endpoint, missing_ok=True)
        if result is None:
            return None
        return base64.b64decode(result["content"])

    def write_file_once(self, path, branch, content, message):
        endpoint = f"/contents/{quote(path)}"
        payload = {"branch": branch, "content": base64.b64encode(content).decode("ascii"), "message": message}
        for attempt in range(3):
            try:
                current = self.read_file(path, branch)
                if current is None:
                    self.json(endpoint, payload, method="PUT")
                    current = self.read_file(path, branch)
                    if current is None:
                        raise GitHubError(None)
                if current != content:
                    raise ValueError("GitHub'da aynı yolda farklı bir dosya var")
                return
            except GitHubError as error:
                if attempt == 2 or error.status not in (None, 409, 422, 500, 502, 503, 504):
                    raise
                time.sleep(2**attempt)

    def upload_asset(self, upload_url, name, content, *, content_type="application/gzip"):
        url = upload_url.split("{", 1)[0]
        target = urlsplit(url)
        if target.scheme != "https" or target.netloc != "uploads.github.com" or not target.path.lower().startswith(
            f"/repos/{self.repository}/releases/"
        ) or not target.path.endswith("/assets") or target.query or target.fragment:
            raise ValueError("GitHub geçersiz bir Release yükleme adresi döndürdü")
        headers = {**self.headers, "Content-Type": content_type, "Accept": "application/vnd.github+json"}
        request = Request(url + "?" + urlencode({"name": name}), data=content, headers=headers, method="POST")
        return json.loads(self._request(request))

    def download_asset(self, asset_id):
        try:
            return self.request(f"/releases/assets/{asset_id}", accept="application/octet-stream")
        except GitHubError as error:
            if error.status not in (301, 302, 303, 307, 308):
                raise
            location = error.headers.get("Location", "")
        target = urlsplit(location)
        if target.scheme != "https" or target.netloc not in {
            "release-assets.githubusercontent.com", "objects.githubusercontent.com",
            "github-releases.githubusercontent.com",
        }:
            raise ValueError("GitHub geçersiz bir Release indirme adresi döndürdü")
        return self._request(Request(location))

    def release_assets(self, release_id):
        for page in range(1, 12):
            assets = self.json(f"/releases/{release_id}/assets?per_page=100&page={page}")
            yield from assets
            if len(assets) < 100:
                return
        raise ValueError("Release eki listesi tamamlanamadı")
