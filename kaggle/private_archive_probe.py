"""Run the synthetic archive handshake against an explicitly selected private repository."""

from datetime import datetime, timezone
import json
import time

from archive import decode_shard, json_bytes, next_attempt, publish_bytes, require, restore_games
from github_storage import GitHub, GitHubError, kaggle_secret
from run_phase1 import write_line


def release_for(client, tag, branch, *, name="Bilge sentetik arşiv provası", body=None):
    endpoint = f"/releases/tags/{tag}"
    release = client.json(endpoint, missing_ok=True)
    if release is not None:
        require(release["name"] == name and release["prerelease"],
                "aynı arşiv etiketi başka bir Release için kullanılıyor")
        return release
    try:
        return client.json("/releases", {
            "tag_name": tag, "target_commitish": branch, "name": name,
            "body": body or "Yalnızca Bilge Aşama 4 sentetik aktarım ve kurtarma provası.", "prerelease": True,
        }, method="POST")
    except GitHubError as error:
        if error.status not in (None, 409, 422):
            raise
        release = client.json(endpoint, missing_ok=True)
        if release is None:
            raise
        require(release["name"] == name and release["prerelease"],
                "aynı arşiv etiketi başka bir Release için kullanılıyor")
        return release


def attach_asset(client, release, name, data, *, content_type="application/gzip"):
    for attempt in range(3):
        matches = [asset for asset in client.release_assets(release["id"]) if asset["name"] == name]
        require(len(matches) <= 1, "aynı arşiv eki birden fazla kez bulundu")
        if matches:
            asset = matches[0]
            require(asset["state"] == "uploaded" and asset["size"] == len(data), "uzak arşiv eki eksik veya farklı")
            require(client.download_asset(asset["id"]) == data, "uzak arşiv eki içeriği farklı")
            return asset["id"]
        try:
            asset = client.upload_asset(release["upload_url"], name, data, content_type=content_type)
        except GitHubError as error:
            if attempt == 2 or error.status not in (None, 409, 422, 500, 502, 503, 504):
                raise
            time.sleep(2**attempt)
            continue
        require(asset["state"] == "uploaded" and asset["size"] == len(data), "GitHub arşiv ekini tamamlayamadı")
        require(client.download_asset(asset["id"]) == data, "uzak arşiv eki içeriği farklı")
        return asset["id"]


def attach_remote(client, release, shard):
    decode_shard(shard.data, shard.metadata)
    return attach_asset(client, release, shard.name, shard.data)


def verify_manifest(content, shard, asset_id):
    manifest = json.loads(content)
    require(isinstance(manifest, dict), "uzak arşiv manifesti bir JSON nesnesi olmalı")
    require(manifest.get("asset_id") == asset_id and bool(manifest.get("verified_at")), "doğrulanmış uzak ek bilgisi eksik")
    require(all(manifest.get(key) == value for key, value in shard.metadata.items()), "uzak arşiv manifesti farklı")
    return manifest


def publish_manifest(client, relative_path, branch, shard, asset_id):
    existing = client.read_file(relative_path, branch)
    if existing is None:
        manifest = {**shard.metadata, "asset_id": asset_id, "verified_at": datetime.now(timezone.utc).isoformat()}
        client.write_file_once(relative_path, branch, json_bytes(manifest), "Record verified Bilge archive probe asset")
    else:
        verify_manifest(existing, shard, asset_id)


def exercise_private_archive(report, repository, commit, root, shards, check_replay):
    token = kaggle_secret("BILGE_ARCHIVE_TOKEN") or kaggle_secret("GITHUB_TOKEN")
    require(token, "Kaggle Secrets'a arşive yazma izinli GITHUB_TOKEN veya BILGE_ARCHIVE_TOKEN bağla")
    client = GitHub(repository, token)
    details = client.json("")
    require(details["private"] is True and details["visibility"] == "private", "arşiv hedefi özel bir GitHub deposu olmalı")
    branch = details["default_branch"]
    tag = f"bilge-archive-probe-{commit[:12]}"
    release = release_for(client, tag, branch)
    restored = root / "github-restored"
    for shard in shards:
        manifest_name = f"{shard.name}.json"
        relative_path = f"archive-probes/{tag}/{manifest_name}"
        prior_manifest = client.read_file(relative_path, branch)
        asset_id = attach_remote(client, release, shard)
        require(client.read_file(relative_path, branch) == prior_manifest, "ek aktarımı manifesti erken değiştirdi")
        # Retry the upload after stopping at the attachment stage.
        require(attach_remote(client, release, shard) == asset_id, "aynı aktarım yeni uzak ek oluşturdu")
        publish_manifest(client, relative_path, branch, shard, asset_id)
        stored = client.read_file(relative_path, branch)
        require(stored is not None, "uzak arşiv manifesti geri alınamadı")
        manifest = verify_manifest(stored, shard, asset_id)
        data = client.download_asset(manifest["asset_id"])
        decode_shard(data, manifest)
        publish_bytes(restored / "assets" / shard.name, data)
        publish_bytes(restored / "manifests" / manifest_name, stored)
        records = restore_games(restored, shard.metadata["run_id"])
        if shard is shards[0]:
            require(len(records) == 2 and next_attempt(records, 1) is None and next_attempt(records, 2) == 1,
                    "GitHub kurtarması yarım kalan işi yeni deneme olarak açamadı")

    require(len(records) == 3 and next_attempt(records, 2) is None, "GitHub kurtarması tamamlanmış kayıtları doğru birleştiremedi")
    for record in records:
        check_replay(record)
    write_line(report, "Aşama 4 özel GitHub aktarımı ve geri yüklemesi geçti. Üç sentetik kayıt tekrar oynatıldı.\n")
    return client, branch
