"""Talk to the vault. It holds the keys that lock everyone's keys, and never gives those out."""
from base64 import b64decode, b64encode

import httpx

from recourse.settings import VAULT_URL


class Vault:
    """An outage or a refusal raises httpx.HTTPError."""

    def __init__(self, token: str, url: str = VAULT_URL):
        self.http = httpx.Client(base_url=f"{url}/v1/transit/", headers={"X-Vault-Token": token}, timeout=5)

    def post(self, path: str, **body) -> dict:
        return self.http.post(path, json=body).raise_for_status().json()["data"]

    def new_person_key(self) -> tuple[bytes, str]:
        """A new key, and the same key locked so that it can be stored."""
        made = self.post("datakey/plaintext/people")
        return b64decode(made["plaintext"]), made["ciphertext"]

    def unwrap(self, name: str, wrapped: list[str]) -> list[bytes | None]:
        """Unlock stored keys. None for one that is damaged."""
        if not wrapped:
            return []
        reply = self.http.post(f"decrypt/{name}", json={"batch_input": [{"ciphertext": each} for each in wrapped]})
        # One damaged key makes the whole reply a 400, but it still carries the others.
        results = (reply.json().get("data") or {}).get("batch_results") if reply.status_code == 400 else None
        if results is None:
            results = reply.raise_for_status().json()["data"]["batch_results"]
        return [None if each.get("error") else b64decode(each["plaintext"]) for each in results]

    def new_case_key(self, name: str):
        self.post(f"keys/{name}")
        self.post(f"keys/{name}/config", deletion_allowed=True)

    def wrap(self, name: str, keys: list[bytes]) -> list[str]:
        batch = [{"plaintext": b64encode(key).decode()} for key in keys]
        return [each["ciphertext"] for each in self.post(f"encrypt/{name}", batch_input=batch)["batch_results"]]

    def sign(self, text: bytes) -> str:
        return self.post("sign/log", input=b64encode(text).decode())["signature"].removeprefix("vault:v1:")

    def log_public_key(self) -> str:
        return self.http.get("keys/log").raise_for_status().json()["data"]["keys"]["1"]["public_key"]

    def delete_case_key(self, name: str):
        reply = self.http.delete(f"keys/{name}")
        if "not found" not in reply.text:  # another worker may have deleted it first
            reply.raise_for_status()
