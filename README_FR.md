<div align="center">

[![Français](https://img.shields.io/badge/FR-Fran%C3%A7ais-2563eb?style=flat-square)](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/README_FR.md) · [![English](https://img.shields.io/badge/EN-English-2563eb?style=flat-square)](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/README.md)

# SDK Python NeoMundi

Mesurez une réponse de votre chatbot en Python. Retrouvez la mesure dans la console et contrôlez le contrat signé associé.

[![Créer une clé API — 500 observations offertes](https://img.shields.io/static/v1?label=API&message=500%20observations%20offertes&color=1d4ed8&style=flat)](https://controltower.neomundi.io/welcome) [![Version du SDK Python / Python SDK version on PyPI](https://img.shields.io/pypi/v/neomundi?style=flat-square&label=PyPI)](https://pypi.org/project/neomundi/)

</div>

<a id="install"></a>

## Installation

Python 3.9 ou plus récent. La seule dépendance d’exécution est `httpx`.

```sh
python -m pip install --upgrade neomundi
```

## Faire une première mesure

[Créez une clé Control Tower](https://controltower.neomundi.io/welcome), puis saisissez-la à l’invite.
Cet exemple envoie une question et sa réponse à NeoMundi et consomme une observation.
Gardez les données d’exemple pour ce premier essai. Aucune clé de fournisseur d’IA n’est nécessaire.

```python
from getpass import getpass
from neomundi import NeoMundiClient

with NeoMundiClient(
    base_url="https://api.neomundi.io",
    api_key=getpass("Clé API Control Tower : "),
) as client:
    result = client.govern(
        llm_prompt="Quelle est la capitale de la France ?",
        llm_response="Paris.",
    )
    print(result.request_id, result.audit.measurement_version)
```

Le terminal affiche le `request_id` et la version de mesure. Conservez les deux.
Retrouvez l’observation dans la [console](https://controltower.neomundi.io/welcome) pour consulter les résultats et exporter le contrat signé si disponible.

**À savoir.** Le SDK 2.3.1 publié peut afficher un `RuntimeWarning` pour la version 3.8.0. Si vous avez reçu un identifiant, inutile de renvoyer la mesure. [Résultats des tests REST](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/docs/COMPATIBILITY_380.md).

<a id="trace"></a>
<a id="measure"></a>

## Intégrer le SDK

| Votre objectif | Exemple ou guide |
|---|---|
| Suivre un appel de votre application | [`client.trace()` et corrélation des identifiants](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/docs/USAGE_FR.md#trace) |
| Lire les indicateurs mesurés et les valeurs manquantes | [`client.govern()` et couverture](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/docs/USAGE_FR.md#measure) |
| Suivre une réponse en cours de génération | [Flux SSE et erreurs](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/docs/STREAMING_FR.md) |
| Utiliser un outil existant | [Intégrations Python](https://github.com/neomundi-io/neomundi-integrations/blob/main/README_FR.md) ou [n8n auto-hébergé](https://github.com/neomundi-io/n8n-nodes-neomundi) |

<a id="verify"></a>

## Vérifier un contrat signé

Téléchargez le contrat JSON sous `preuve.json`. La vérification publique envoie l’identifiant seul, sans clé ni fichier, et ne consomme aucune observation.
La fonction ci-dessous compare l’identifiant et l’empreinte déclarés dans l’export avec ceux du contrat signé conservé par le service.
Elle ne recalcule pas l’empreinte du fichier local et ne certifie pas l’exactitude de la réponse.

```python
import json
from pathlib import Path

def check_receipt(client, filename):
    contract = json.loads(Path(filename).read_text(encoding="utf-8"))
    request_id = contract["identity"]["request_id"]
    digest = contract["integrity"]["payload_hash"]
    receipt = client.verify(request_id)
    matches = (
        receipt.valid is True
        and receipt.signature_valid is True
        and receipt.payload_hash_match is True
        and receipt.raw.get("request_id") == request_id
        and isinstance(digest, str) and len(digest) == 64
        and receipt.raw.get("payload_hash") == digest
        and receipt.raw.get("stored_payload") == "available"
        and receipt.raw.get("verified_against") == "stored_signed_payload"
    )
    return receipt, matches
```

Avant de relancer le premier exemple, définissez la fonction ci-dessus. Dans le bloc `with`, remplacez l’appel à `govern` et le `print` par ces lignes.

```python
    verdict, correspondance = check_receipt(client, "preuve.json")
    print(verdict.valid, verdict.reason, correspondance)
```

`verdict.valid` vaut `True`, `False` ou `None`. Si le contrat manque ou que le reçu est inutilisable, le résultat reste indéterminé (`None`).

## Documentation

- [Guide Python, exemples hors ligne et qualification](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/docs/USAGE_FR.md) · [Guide pilote](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/PILOT_INTEGRATION_GUIDE_FR.md) · [Limites](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/KNOWN_LIMITATIONS_FR.md)
- [Confidentialité et conservation](https://github.com/neomundi-io/neomundi-io-data-protection/blob/main/README_FR.md). Certains résultats peuvent contenir des extraits de la réponse. Évitez les données sensibles.
- [Référence en ligne](https://neomundi-python-sdk.readthedocs.io/) · [Licence Apache-2.0 du SDK](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/LICENSE) · [Périmètre de la licence](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/LICENSE_NOTICE.md)
