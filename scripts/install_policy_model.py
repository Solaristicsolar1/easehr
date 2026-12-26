"""Install one pinned Model2Vec release. No application credentials required."""

from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from easehr.modules.organisations.embeddings import (
    DIGESTS,
    DIRECTORY,
    MODEL,
    REVISION,
    verify,
)


def main() -> None:
    if DIRECTORY.exists():
        verify(DIRECTORY)
        print("Policy encoder already verified.")
        return
    DIRECTORY.parent.mkdir(exist_ok=True, mode=0o700)
    with TemporaryDirectory(dir=DIRECTORY.parent) as tmp:
        folder = Path(tmp)
        with httpx.Client(timeout=90, follow_redirects=True) as client:
            for name in DIGESTS:
                url = f"https://huggingface.co/{MODEL}/resolve/{REVISION}/{name}"
                with client.stream("GET", url) as response:
                    response.raise_for_status()
                    with (folder / name).open("xb") as file:
                        for chunk in response.iter_bytes():
                            if file.tell() + len(chunk) > 32_000_000:
                                raise ValueError("Unexpected model size")
                            file.write(chunk)
        verify(folder)
        folder.rename(DIRECTORY)
    print("Policy encoder verified and installed.")


if __name__ == "__main__":
    main()
