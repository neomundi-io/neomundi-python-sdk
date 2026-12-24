<div align="center">

[![Français](https://img.shields.io/badge/FR-Fran%C3%A7ais-2563eb?style=flat-square)](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/README_FR.md) · [![English](https://img.shields.io/badge/EN-English-2563eb?style=flat-square)](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/README.md)

# SDK Python NeoMundi

Instrumentez votre application Python, lancez une première mesure et vérifiez les preuves associées.

[![Créer une clé API — 500 observations offertes](https://img.shields.io/static/v1?label=API&message=500%20observations%20offertes&color=1d4ed8&style=flat)](https://controltower.neomundi.io/welcome)

[Installation](#install) · [Première mesure](#faire-une-première-mesure) · [Vérifier les preuves](#verify) · [Documentation](https://neomundi-python-sdk.readthedocs.io/)

[![Version du SDK Python / Python SDK version on PyPI](https://img.shields.io/pypi/v/neomundi?style=flat-square&label=PyPI)](https://pypi.org/project/neomundi/)

</div>

---

**INSTALL → TRACE → MEASURE → VERIFY.** Le SDK couvre ces quatre étapes ; la
cinquième, **ACT**, est servie par les exports et les attestations de la
plateforme.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/neomundi-io/neomundi-python-sdk/main/docs/assets/sdk-journey-fr-dark.svg">
    <img alt="Parcours du SDK Python NeoMundi : installer le client, instrumenter un appel IA, examiner les mesures et leur couverture, puis vérifier les preuves techniques disponibles." src="https://raw.githubusercontent.com/neomundi-io/neomundi-python-sdk/main/docs/assets/sdk-journey-fr-light.svg" width="100%">
  </picture>
</p>

| Étape | API | Ce que vous obtenez |
|---|---|---|
| **INSTALL** | `pip install neomundi` | Une seule dépendance d'exécution (`httpx`), Python 3.9+ |
| **TRACE** | `client.trace()` | Latence mesurée, votre identifiant de corrélation apparié au `request_id` du serveur, une trace journalisable |
| **MEASURE** | `client.govern()` (REST) · `client.stream()` (SSE) | Les signaux mesurés, leur couverture et la version de mesure |
| **VERIFY** | `client.verify()` · `client.verify_audit_certificate()` · `verify_evidence_archive()` | Contrôle serveur de l'empreinte et de la signature Ed25519, et intégrité d'archive par le vérificateur Evidence indépendant |

## INSTALL

```sh
python -m pip install --upgrade neomundi

# Depuis la source, pour contribuer
git clone https://github.com/neomundi-io/neomundi-python-sdk.git
cd neomundi-python-sdk
python -m pip install -e ".[dev]"
```

Vous choisissez l'environnement de l'API explicitement avec `base_url`, et vous
passez votre clé explicitement avec `api_key` : le SDK envoie ses appels là où
vous le dirigez et ne lit aucun identifiant de lui-même.

Le SDK est sous [Apache-2.0](LICENSE) (voir les
[frontières de licence](LICENSE_NOTICE.md)). L'API de mesure hébergée est un
service commercial facturé à l'usage ;
[créez une clé](https://controltower.neomundi.io/welcome) avec 500 observations
offertes.

## Faire une première mesure

L’adresse de l’API hébergée est `https://api.neomundi.io`. Pour les exemples
suivants, donnez cette valeur à `NEOMUNDI_BASE_URL`. Utilisez HTTPS pour les
serveurs distants. En local, HTTP est aussi accepté sur `localhost`,
`127.0.0.1` ou `[::1]`.

Exécutez cet exemple dans un terminal Python avec votre clé Control Tower.
Il envoie une observation avec des données d’exemple et consomme une unité
de votre quota. Vous n’avez besoin d’aucune clé de fournisseur d’IA.
Les services de mesure reçoivent les textes soumis. Évitez les données
sensibles. Saisissez votre clé à l’invite pour la garder hors de l’historique.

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

Gardez l’identifiant affiché pour retrouver la mesure dans Control Tower.
Le SDK 2.3.1 publié peut encore émettre un `RuntimeWarning` pour `3.8.0`.
Le code source intègre désormais la [qualification REST](docs/COMPATIBILITY_380.md).
Un avertissement seul ne justifie pas un nouvel envoi.
Pour vérifier une signature, il faut aussi disposer du contrat signé associé
à cette mesure.

## TRACE

```python
import os
from neomundi import NeoMundiClient

with NeoMundiClient(
    api_key=os.environ["NEOMUNDI_API_KEY"],
    base_url=os.environ["NEOMUNDI_BASE_URL"],
) as client:

    with client.trace(client_trace_id="commande-4711", model_name="gpt-4o") as trace:
        reponse, usage = mon_application(question)    # votre propre appel
        trace.record(
            prompt=question,
            response=reponse,
            token_count=usage.total_tokens,           # le compte rendu par votre fournisseur
        )

    record = trace.record_
    record.latency_ms     # mesuree autour de votre bloc avec time.monotonic()
    record.request_id     # l'identifiant serveur, votre cle de correlation
    record.acknowledged   # le serveur a traite la mesure
    record.to_dict()      # journalisable : longueurs seulement, sans texte
```

- Refermer une trace soumet une mesure via `POST /v1/govern`.
- La trace est soumise dès que `token_count` est enregistré : chaque
  observation porte le compte réellement rendu par votre fournisseur.
- `submit=False` garde la trace en local : aucun appel réseau, et `outcome`
  vaut `not_submitted_local_only`. Le client contrôle le format de la clé
  (`ct_live_`, `ct_test_`, `ct_trial_`) à la construction.
- Conservez le couple `(client_trace_id, request_id)` dans vos journaux pour
  relier vos traces aux enregistrements serveur.
- En SSE, `record.registered` porte la confirmation de persistance du serveur.
  En REST, lisez-la avec `record.result.get("log_persisted")`.

## MEASURE

```python
result = client.govern(
    token_count=128,                               # usage observe
    latency_ms=842.0,                              # latence mesuree
    llm_prompt="Quelle est la capitale de la France ?",
    llm_response="Paris.",
)
result.governance.decision          # ALLOW / FLAG
result.format_score("g_score")      # un score absent reste None
result.measured_signals             # les signaux mesures
result.unmeasured_signals           # les autres, chacun avec sa raison
result.audit.measurement_version    # la version sur laquelle comparer
result.token_count_source           # "caller_declared"
result.contract_version             # "neomundi.govern.rest/1.0"
```

- Transmettez les métriques d'exécution que vous avez mesurées. `token_count`
  et `latency_ms` sont facultatifs ; le serveur nomme chaque métrique omise
  dans `measurement.absent_runtime_metrics`.
- `llm_response` déclenche les contrôles sémantiques. Un appel limité aux
  métriques rend `measurement.status: not_attempted`.
- Un signal est publié sous forme de nombre uniquement s'il a été mesuré ;
  sinon il vaut `None` et figure dans `unmeasured_signals` avec sa raison.

Pour le proxy de génération SSE, qui appelle votre fournisseur avec votre clé
de fournisseur, voir [le guide du flux](docs/STREAMING_FR.md) :

```python
stream_result.log_persisted      # confirmation d'enregistrement cote serveur
stream_result.log_write          # already_exists / already_exists_divergent / failed
stream_result.token_count_source # provider_usage, ou chunk_count_fallback
stream_result.token_count_unit   # "tokens", ou "chunks" sur le chemin de repli
```

Lisez `token_count_unit` avant de comparer deux observations de flux.

## VERIFY

**Authenticité de l’émission**

Pour un contrat déjà signé, enregistrez le JSON téléchargé depuis la
[console](https://controltower.neomundi.io/welcome) sous `preuve.json`.
Avec le SDK 2.3.1, le contrôle public ne transmet ni la clé du SDK ni le
fichier et ne consomme aucune observation.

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

Définissez cette fonction avant le premier exemple, puis remplacez l’appel à
`govern` et la ligne `print` par ces deux lignes dans le bloc `with` du client.

```python
    verdict, correspondance = check_receipt(client, "preuve.json")
    print(verdict.valid, verdict.reason, correspondance)
```

`verdict.valid` vaut `True`, `False` ou `None` si le contrat est absent ou le
reçu inexploitable. La correspondance relie l’identifiant et l’empreinte de
l’export à un contrat enregistré valide. Ce contrôle ne recalcule pas
l’empreinte du fichier local et ne certifie pas la véracité de la réponse.

Pour un certificat d’audit, passez le `sha256` imprimé sur le PDF à
`client.verify_audit_certificate(audit_trail_id, sha256=empreinte)`.

**Intégrité d'archive** — déléguée au vérificateur Evidence indépendant.

```sh
python -m pip install neomundi-evidence-verify
```

```python
from neomundi import verify_evidence_archive

issue = verify_evidence_archive("archive.zip")
issue.exit_code              # 0 a 4, le code du verificateur
issue.verification_performed # True quand le verificateur a tourne (codes 0 a 2)
issue.passed                 # True / False / None
```

Le SDK exécute `neomundi-evidence` et republie tels quels son verdict et son
code de sortie. Pour rejouer le corpus de conformité publié, clonez le
[Gateway Evidence](https://github.com/neomundi-io/neomundi-evidence-gateway).

## Qualification

- **REST 3.8.0**. Les deux guides ont chacun produit cinq indicateurs
  mesurés le 23 décembre 2026. Le 24 décembre, le SDK a relu deux
  observations après authentification sans perte de données. Les deux
  schémas déployés sont identiques aux références. Les
  [résultats](docs/COMPATIBILITY_380.md) incluent des flux SSE rejoués
  localement. Un essai SSE en production reste à faire pour cette version.

- **Qualifié en direct contre la production en version de mesure `3.5.0`
  le 2026-11-26** : REST (quatre appels couvrant chaque combinaison de
  métriques d'exécution) et SSE (un flux authentifié, intégrité vérifiée).
  Preuves sous [`docs/evidence/`](docs/evidence/).
- Persistance REST vérifiée en production le 2026-11-15.
- Tests hors ligne et parité des schémas déployés exécutés en CI sous
  Python 3.9, 3.11, 3.12 et 3.13.
- Le code source déclare `3.3.0`, `3.3.1`, `3.5.0` et `3.8.0` pour REST dans
  `models.VERIFIED_MEASUREMENT_VERSIONS`. REST et SSE partagent un seul
  avertissement par version inconnue dans chaque processus. Comparez les
  mesures uniquement à version de mesure identique.

Détails : [périmètre de preuve 3.5.0](docs/COMPATIBILITY_350.md) ·
[vérifications effectuées](docs/VERIFICATION_V2.md).

## Construit sur ce SDK

La bibliothèque d'intégrations attache le SDK aux points d'accroche existants de
votre framework. Le niveau de preuve de chaque intégration est calculé par la
CI depuis une preuve versionnée.

| Votre pile | Paquet | Preuve |
|---|---|---|
| LangChain | [`langchain-neomundi`](https://pypi.org/project/langchain-neomundi/) | **E2** |
| LiteLLM | [`litellm-neomundi`](https://pypi.org/project/litellm-neomundi/) | **E2** |
| MLflow | [`mlflow-neomundi`](https://pypi.org/project/mlflow-neomundi/) | **E2** |
| Microsoft Agent Framework | [`agent-framework-neomundi`](https://pypi.org/project/agent-framework-neomundi/) | **E2** |
| SDK OpenAI Agents | [`openai-agents-neomundi`](https://pypi.org/project/openai-agents-neomundi/) | **E2** |
| OpenTelemetry | [`otel-neomundi`](https://pypi.org/project/otel-neomundi/) | **E2** |
| Langfuse | [`langfuse-neomundi`](https://pypi.org/project/langfuse-neomundi/) | **E2** |

Les intégrations laissent votre application hôte tourner, rendent une issue
explicite à chaque exécution et enregistrent une observation dès que le
fournisseur publie un compte de jetons. Avec `submit=False`, les intégrations
OpenTelemetry, LiteLLM, MLflow, OpenAI Agents et Agent Framework fonctionnent
sans aucune clé.

**[Bibliothèque d'intégrations](https://github.com/neomundi-io/neomundi-integrations)** ·
**[Catalogue](https://github.com/neomundi-io/neomundi-integrations/blob/main/CATALOG_FR.md)**

## Flux de données

`llm_prompt` et `llm_response` sont traités en mémoire par le service de
mesure, hébergé en Suisse. La plateforme conserve la longueur du prompt et,
quand le score de factualité dépasse son seuil, des extraits de la réponse dans
`quality.suspect_phrases`. `rag_context` et `documents` sont traités en mémoire
uniquement. Trois signaux sur cinq tournent sur des modèles hébergés sur la
machine du service ; la factualité et l'instabilité sémantique font appel à un
sous-traitant. `TraceRecord` ne porte que des longueurs : vos traces sont
journalisables telles quelles.

Détail complet et rétention :
[flux de données et confidentialité](https://github.com/neomundi-io/neomundi-io-data-protection).

## Documentation

- [Cycle de vie SSE, erreurs et intégrité](docs/STREAMING_FR.md) · [English](docs/STREAMING.md)
- [Contrat REST](docs/CONTRAT_API.md) · [Référence de mesure](docs/LIMITES.md)
- [Résultats de vérification et qualification réelle](docs/VERIFICATION_V2.md) · [Périmètre de preuve 3.5.0](docs/COMPATIBILITY_350.md)
- [Migration depuis la v0.1](docs/MIGRATION_V2.md) · [Audit du SDK](docs/AUDIT_SDK_V2.md) · [Audit install/trace/measure/verify](docs/AUDIT_INSTALL_TRACE_MEASURE_VERIFY.md)
- [Guide pilote REST](PILOT_INTEGRATION_GUIDE_FR.md) · [English](PILOT_INTEGRATION_GUIDE.md)
- [Notes techniques](KNOWN_LIMITATIONS_FR.md)

## Le lancer

Tous les exemples tournent hors ligne sur un transport simulé.

```sh
python -m pip install -e ".[dev]"
python -m pytest tests
python examples/05_parcours_complet.py    # INSTALL -> TRACE -> MEASURE -> VERIFY
python -m build
```

La version du SDK est une version client ; comparez les observations sur
`result.audit.measurement_version`.
