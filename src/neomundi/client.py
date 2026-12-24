"""Client HTTP synchrone pour l'API NeoMundi.

REST post-call et proxy de génération SSE. Les deux routes ont des
requêtes et des enveloppes finales distinctes — voir docs/STREAMING.md.
"""

from __future__ import annotations

import json
import math
import time
from types import TracebackType
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple, Type

import httpx

from ._retry import NO_RETRY, RetryPolicy
from .errors import (
    ConfigurationError,
    InvalidResponseError,
    NetworkError,
    TimeoutError,
    api_error_for_status,
)
from .models import GovernResult, warn_on_measurement_version
from .streaming import GovernStream, build_stream_request_body
from .trace import Trace
from .verification import (
    AUDIT_VERIFY_PATH,
    RGC_VERIFY_PATH,
    AuditCertificateVerification,
    ContractVerification,
)

__all__ = ["NeoMundiClient", "GOVERN_PATH", "KEY_PREFIXES"]

#: Chemin de la route, relevé de `app/main.py` (préfixe `/v1`) et de
#: `app/api/v1/governance.py:94` (préfixe de routeur `/govern`).
GOVERN_PATH = "/v1/govern"

#: Préfixes acceptés par le serveur — `app/auth/api_key.py:83-88`.
KEY_PREFIXES = ("ct_live_", "ct_test_", "ct_trial_")

_DEFAULT_TIMEOUT = httpx.Timeout(connect=10.0, read=60.0, write=10.0, pool=10.0)

_USER_AGENT_BASE = "neomundi-python-sdk"


class NeoMundiClient:
    """Client synchrone de l'API NeoMundi.

    Exemple :

        from neomundi import NeoMundiClient

        with NeoMundiClient(api_key="ct_test_...", base_url="https://...") as c:
            result = c.govern(
                token_count=128,
                latency_ms=842.0,
                llm_response="La capitale de la France est Paris.",
                llm_prompt="Quelle est la capitale de la France ?",
            )
            print(result.governance.decision, result.format_score("g_score"))

    Args:
        api_key: clé NeoMundi. Son **format** est vérifié localement, pour
            qu'une clé manifestement invalide ne consomme pas un
            aller-retour — et surtout pas un quota.
        base_url: racine de l'API, sans le `/v1`. Aucune valeur par
            défaut : le SDK ne suppose pas d'hôte, afin qu'aucun appel ne
            parte vers un environnement non choisi.
        timeout: `httpx.Timeout`, ou un flottant appliqué aux quatre
            phases. Le défaut en lecture est de 60 s, dérivé du backend :
            les trois évaluateurs tournent en parallèle sur un Ollama CPU
            et `/v1/govern` les attend tous.
        retry: politique de réessai. **`NO_RETRY` par défaut** — la route
            n'est pas idempotente, voir `neomundi._retry`.
        transport: transport httpx injectable, pour les tests. Fourni, il
            est utilisé pour construire le client interne.
        http_client: client httpx déjà construit. Fourni, il est utilisé
            tel quel et **n'est pas fermé** par ce SDK : on ne ferme pas
            ce qu'on n'a pas créé.
        user_agent: suffixe ajouté à l'en-tête `User-Agent`.

    Raises:
        ConfigurationError: si la clé, l'URL ou le délai sont invalides.
            Levée à la construction, avant tout réseau.
    """

    def __init__(
        self,
        api_key: str,
        base_url: str,
        *,
        timeout: "httpx.Timeout | float | None" = None,
        retry: RetryPolicy = NO_RETRY,
        transport: Optional[httpx.BaseTransport] = None,
        http_client: Optional[httpx.Client] = None,
        user_agent: Optional[str] = None,
    ) -> None:
        self._api_key = _validate_api_key(api_key)
        self._base_url = _validate_base_url(base_url)
        self._timeout = _coerce_timeout(timeout)
        if not isinstance(retry, RetryPolicy):
            raise ConfigurationError(
                "retry must be a RetryPolicy. Enabling retries on a "
                "non-idempotent route is an explicit decision: build "
                "RetryPolicy(max_attempts=...) instead of passing a boolean."
            )
        self._retry = retry

        from . import __version__

        ua = f"{_USER_AGENT_BASE}/{__version__}"
        if user_agent:
            ua = f"{ua} {user_agent}"
        self._headers = {
            "X-API-Key": self._api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": ua,
        }

        if http_client is not None:
            self._client = http_client
            self._owns_client = False
        else:
            self._client = httpx.Client(
                base_url=self._base_url,
                timeout=self._timeout,
                transport=transport,
            )
            self._owns_client = True

    # ------------------------------------------------------------------
    # Cycle de vie
    # ------------------------------------------------------------------

    def close(self) -> None:
        """Ferme le client HTTP interne, s'il a été créé par ce SDK."""
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> "NeoMundiClient":
        return self

    def __exit__(
        self,
        exc_type: Optional[Type[BaseException]],
        exc: Optional[BaseException],
        tb: Optional[TracebackType],
    ) -> None:
        self.close()

    @property
    def is_closed(self) -> bool:
        return bool(self._client.is_closed)

    @property
    def base_url(self) -> str:
        return self._base_url

    def __repr__(self) -> str:
        """Représentation **sans la clé**.

        Seuls le préfixe et les quatre derniers caractères sont montrés,
        pour permettre de distinguer deux clés sans en révéler aucune.
        """
        return (
            f"NeoMundiClient(base_url={self._base_url!r}, "
            f"api_key={_mask_key(self._api_key)!r}, "
            f"retry={'on' if self._retry.enabled else 'off'})"
        )

    # ------------------------------------------------------------------
    # POST /v1/govern
    # ------------------------------------------------------------------

    def govern(
        self,
        *,
        token_count: int | None = None,
        latency_ms: float | None = None,
        cost: Optional[float] = None,
        semantic_risk: Optional[float] = None,
        prompt_length: Optional[int] = None,
        response_length: Optional[int] = None,
        model_name: Optional[str] = None,
        llm_response: Optional[str] = None,
        llm_prompt: Optional[str] = None,
        source_type: str = "llm",
        mode: str = "OBS",
        rag_context: Optional[Sequence[str]] = None,
        documents: Optional[Iterable[Mapping[str, str]]] = None,
        metadata: Optional[Mapping[str, Any]] = None,
        extra: Optional[Mapping[str, Any]] = None,
    ) -> GovernResult:
        """Soumet une observation à `POST /v1/govern`.

        **Appel post-call** : l'appelant a déjà interrogé son modèle, puis
        envoie ici les métriques réelles de la réponse obtenue.

        Les noms de paramètres reprennent **exactement** ceux du contrat
        serveur (`GovernRequest` / `RawMetrics`). Aucun renommage : un
        troisième vocabulaire, après celui du serveur et celui du
        glossaire, serait la pire option.

        Args:
            token_count: nombre de tokens de la réponse. **Facultatif
                depuis BL-V1-001** : à omettre, et non à mettre à zéro,
                quand aucun compte n'a été mesuré.
            latency_ms: latence observée, en millisecondes. **Facultative
                depuis BL-V1-001**, même règle.

                🔴 **Ne jamais substituer `0` à une métrique non mesurée.**
                Le contrat serveur l'énonce : zéro est la valeur **la plus
                favorable** que leur terme puisse prendre — `latency_ms=0`
                produit un `latency_score` parfait. Omettre est la seule
                option honnête, et le serveur y répond en **nommant** les
                métriques absentes dans `measurement.absent_runtime_metrics`.
                Ce SDK n'en substitue aucune.
            cost: coût de l'opération, **dans l'unité de l'appelant**. Le
                serveur n'y attache aucune devise : la valeur est divisée
                par un plafond par type de source pour produire un ratio
                sans dimension. L'exigence est donc la **cohérence** —
                utiliser la même unité pour toutes les requêtes d'une même
                intégration, sinon `cost_proxy` ne compare rien.
            semantic_risk: risque sémantique déclaré par l'appelant,
                dans `[0,1]`. **Écrasé par la mesure serveur** si
                `llm_response` est fourni et que la modération aboutit.
            prompt_length: longueur du prompt, **en caractères** (c'est la
                convention à laquelle la description du champ serveur
                s'engage). Attention : la route la lit comme `tokens_in`
                pour calculer `volumetric_density`, qui est donc un ratio
                tokens/caractères — ce que le champ
                `density.volumetric_density_basis` déclare.
            response_length: longueur de la réponse, **en caractères**. Ce
                champ **entre dans un calcul** côté serveur : au-delà de
                2000, il participe à la classification « long-form safe »,
                qui peut transformer un FLAG en ALLOW.
            model_name: identifiant du modèle interrogé par l'appelant.
            llm_response: texte de la réponse. **C'est ce paramètre qui
                déclenche les contrôles sémantiques serveur** (modération,
                cohérence, factualité). Sans lui, aucun signal n'est
                mesuré et `measurement.status` vaut `not_attempted`.
            llm_prompt: texte du prompt, utilisé pour la cohérence et pour
                le contexte du juge.
            source_type: `llm` | `iot` | `financial`. Détermine les
                plafonds de normalisation du bloc runtime.
            mode: `OBS`, seule valeur acceptée par le serveur.
            rag_context: passages documentaires (chemin historique).
            documents: corpus `{"title": ..., "text": ...}` pour le juge
                d'ancrage. Requiert le palier TIER_02+ côté serveur.
            metadata: dictionnaire opaque, transmis pour le traçage.
            extra: clés supplémentaires fusionnées à la racine du corps.
                Échappatoire de compatibilité ascendante, pour exploiter
                un champ de requête ajouté au serveur sans attendre une
                version du SDK. **Non validé.**

        Les paramètres laissés à `None` **ne sont pas envoyés** : le
        serveur applique alors ses propres valeurs par défaut, documentées
        dans son modèle. Le SDK ne décide pas qu'un coût absent vaut
        `0.0`.

        Returns:
            GovernResult — jamais `None`, jamais partiellement construit.

        Raises:
            ConfigurationError: paramètre invalide, détecté avant l'appel.
            AuthenticationError: 401.
            PaymentRequiredError: 402 (quota, solde ou budget de clé).
            PayloadTooLargeError: 413.
            ValidationError: 422.
            RateLimitError: 429, avec `retry_after`.
            ServerError: 5xx.
            TimeoutError / NetworkError: aucune réponse obtenue.
            InvalidResponseError: réponse 2xx inexploitable.
        """
        body = _build_request_body(
            token_count=token_count,
            latency_ms=latency_ms,
            cost=cost,
            semantic_risk=semantic_risk,
            prompt_length=prompt_length,
            response_length=response_length,
            model_name=model_name,
            llm_response=llm_response,
            llm_prompt=llm_prompt,
            source_type=source_type,
            mode=mode,
            rag_context=rag_context,
            documents=documents,
            metadata=metadata,
            extra=extra,
        )
        response = self._request("POST", GOVERN_PATH, body)
        return _parse_govern_response(response)

    # ------------------------------------------------------------------
    # TRACE — instrumentation de l'appel de l'appelant
    # ------------------------------------------------------------------

    def trace(self, **kwargs: Any) -> Trace:
        """Ouvre une trace autour de l'appel que l'application va faire.

            with client.trace(model_name="gpt-4o") as t:
                reply = my_llm(question)
                t.record(prompt=question, response=reply,
                         token_count=usage.total_tokens)
            t.record_.request_id  # identifiant serveur de l'observation

        **Il n'existe aucune route de traçage sur l'API** : refermer la
        trace soumet `POST /v1/govern`, donc une mesure facturée. Ce
        n'est pas `govern()` déguisé en « trace-only » — c'est l'étape
        d'instrumentation qui alimente la mesure, et elle le dit :

        * la latence est **mesurée** localement, plus déclarée à la main ;
        * `token_count` reste **exigé de l'appelant** : sans lui, rien
          n'est envoyé ;
        * `TraceRecord.registered` vaut `None`, parce que cette route ne
          publie aucune confirmation d'enregistrement ;
        * `submit=False` n'ouvre aucune socket.

        Voir `neomundi.trace` pour le détail, et `TraceRecord.from_stream`
        pour le seul chemin où l'enregistrement est confirmé.
        """
        return Trace(self, **kwargs)

    # ------------------------------------------------------------------
    # VERIFY — routes publiques, sans clé, non facturées
    # ------------------------------------------------------------------

    def verify(self, request_id: str) -> ContractVerification:
        """Vérifie le contrat RGC signé d'une observation.

        `GET /v1/rgc/verify/{request_id}` contrôle l'empreinte et la
        signature du contrat enregistré. Le résultat brut précise la source
        vérifiée dans `verified_against` si le serveur la fournit.
        Cette route publique est appelée sans la clé du client.

        Ce que cela établit : l'enregistrement a bien été émis par cette
        plateforme et n'a pas été altéré depuis. Ce que cela n'établit
        pas : que la réponse de l'IA mesurée soit vraie.

        Un 404 — aucun contrat RGC émis pour cette observation — rend
        `valid is None`, **pas** `False` : il n'y a rien à vérifier.
        L'émission d'un contrat est un appel distinct pour les comptes
        éligibles (`POST /v1/rgc/contracts/{request_id}`). Cette méthode
        ne crée pas de contrat.
        """
        if not isinstance(request_id, str) or not request_id.strip():
            raise ConfigurationError("request_id must be a non-empty string.")
        path = RGC_VERIFY_PATH.format(request_id=request_id.strip())
        response = self._request("GET", path, None, public=True, tolerated_statuses=(404,))
        return ContractVerification.from_payload(
            request_id.strip(), _json_or_none(response), response.status_code
        )

    def verify_audit_certificate(
        self, audit_trail_id: str, *, sha256: Optional[str] = None
    ) -> AuditCertificateVerification:
        """Vérifie un certificat d'audit de palier 03.

        `GET /v1/audit/verify/{audit_trail_id}` : route **publique**,
        conçue pour un auditeur qui n'a que le document.

        ⚠ **Sans `sha256`, rien n'est vérifié.** Aucune empreinte n'est
        conservée à l'émission : la seule chose comparable est celle
        imprimée sur le certificat. Omettre l'argument rend donc
        `valid is None` et une empreinte simplement *recalculée*.
        """
        if not isinstance(audit_trail_id, str) or not audit_trail_id.strip():
            raise ConfigurationError("audit_trail_id must be a non-empty string.")
        if sha256 is not None and (not isinstance(sha256, str) or not sha256.strip()):
            raise ConfigurationError(
                "sha256 must be a non-empty string, or omitted."
            )
        path = AUDIT_VERIFY_PATH.format(audit_trail_id=audit_trail_id.strip())
        if sha256:
            path = path + "?sha256=" + sha256.strip()
        response = self._request("GET", path, None, public=True, tolerated_statuses=(404,))
        return AuditCertificateVerification.from_payload(
            audit_trail_id.strip(), _json_or_none(response), response.status_code
        )

    # ------------------------------------------------------------------
    # Transport
    # ------------------------------------------------------------------

    def stream(
        self,
        *,
        prompt: str,
        provider_api_key: str,
        model: str,
        provider: Optional[str] = None,
        system_prompt: Optional[str] = None,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        mode: str = "OBS",
        metadata: Optional[Mapping[str, Any]] = None,
        max_event_bytes: int = 1024 * 1024,
        max_response_bytes: int = 16 * 1024 * 1024,
    ) -> "GovernStream":
        """Open POST /v1/govern/stream lazily; prefer ``with client.stream(...)``.

        This route GENERATES a response with the supplied provider key.
        It may incur provider cost and a NeoMundi quota charge. It is not
        govern() encoded as SSE. Model selection is explicit. RetryPolicy
        never applies here: no automatic replay/reconnect on this POST.

        Iterate StreamEvent objects. After done, stream.result contains a
        StreamResult, not a fabricated REST GovernResult. Closing early
        retains partial response_text but does not manufacture a result.
        """
        body = build_stream_request_body(
            prompt=prompt, provider_api_key=provider_api_key, model=model,
            provider=provider, system_prompt=system_prompt,
            max_tokens=max_tokens, temperature=temperature, mode=mode,
            metadata=metadata,
        )
        return GovernStream(
            self._client, self._base_url + "/v1/govern/stream", body,
            self._headers, self._timeout, max_event_bytes=max_event_bytes,
            max_response_bytes=max_response_bytes,
        )

    govern_stream = stream

    def _request(
        self,
        method: str,
        path: str,
        body: Optional[Dict[str, Any]],
        *,
        public: bool = False,
        tolerated_statuses: Tuple[int, ...] = (),
    ) -> httpx.Response:
        """Émet la requête et applique la politique de réessai.

        Générique sur la méthode et le chemin, pour qu'une route
        supplémentaire n'impose pas de réécrire cette couche.

        `tolerated_statuses` nomme les statuts d'erreur qui sont une
        **réponse**, et non un échec : le 404 des routes de vérification
        dit « aucun enregistrement de ce genre », ce qui est une
        information exacte et attendue. Tout autre statut d'erreur lève,
        comme avant.
        """
        attempt = 0
        while True:
            attempt += 1
            try:
                if public:
                    # Build separately: a shared client's default headers,
                    # cookies and authentication belong to private calls.
                    request = httpx.Request(
                        method,
                        self._base_url + path,
                        headers={k: self._headers[k] for k in ("Accept", "User-Agent")},
                    )
                    response = self._client.send(request, auth=None, follow_redirects=False)
                else:
                    response = self._client.request(
                        method,
                        self._base_url + path,
                        json=body,
                        headers=self._headers,
                        follow_redirects=False,
                    )
            except httpx.TimeoutException as exc:
                # JAMAIS réessayé, quelle que soit la politique : la
                # requête a peut-être été exécutée et facturée.
                raise TimeoutError(
                    f"Timeout on {method} {path}: {type(exc).__name__}. "
                    "The server may have processed the request: check whether "
                    "the observation exists before replaying it."
                ) from exc
            except httpx.HTTPError as exc:
                raise NetworkError(
                    f"Transport failure on {method} {path}: "
                    f"{type(exc).__name__}: {exc}"
                ) from exc

            if 200 <= response.status_code < 300:
                return response
            if response.status_code in tolerated_statuses:
                return response

            error = _build_api_error(response)

            if self._retry.should_retry(response.status_code, attempt):
                retry_after = getattr(error, "retry_after", None)
                time.sleep(self._retry.delay_for(attempt, retry_after))
                continue

            raise error

    # ------------------------------------------------------------------
    # Exposé pour les tests et la réutilisation
    # ------------------------------------------------------------------

    @staticmethod
    def build_request_body(**kwargs: Any) -> Dict[str, Any]:
        """Construit le corps de requête sans l'envoyer.

        Fonction pure, exposée pour l'inspection, les tests et un futur
        client asynchrone.
        """
        return _build_request_body(**kwargs)


# ---------------------------------------------------------------------
# Fonctions pures — séparées du transport pour un futur client async
# ---------------------------------------------------------------------

def _build_request_body(
    *,
    token_count: int | None = None,
    latency_ms: float | None = None,
    cost: Optional[float] = None,
    semantic_risk: Optional[float] = None,
    prompt_length: Optional[int] = None,
    response_length: Optional[int] = None,
    model_name: Optional[str] = None,
    llm_response: Optional[str] = None,
    llm_prompt: Optional[str] = None,
    source_type: str = "llm",
    mode: str = "OBS",
    rag_context: Optional[Sequence[str]] = None,
    documents: Optional[Iterable[Mapping[str, str]]] = None,
    metadata: Optional[Mapping[str, Any]] = None,
    extra: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Assemble le corps de `GovernRequest`.

    Les champs laissés à `None` sont **omis**, afin que le serveur
    applique ses propres valeurs par défaut documentées. Le SDK n'en
    invente aucune.
    """
    # Les deux métriques d'exécution sont facultatives depuis BL-V1-001.
    # Quand elles sont fournies, la validation est **inchangée** : un
    # appelant existant obtient exactement la même requête et exactement les
    # mêmes refus. Quand elles sont absentes, elles sont **omises** du corps
    # — jamais remplacées par zéro, qui serait la valeur la plus favorable
    # que leur terme puisse prendre.
    raw_metrics: Dict[str, Any] = {}

    if token_count is not None:
        if isinstance(token_count, bool) or not isinstance(token_count, int):
            raise ConfigurationError("token_count must be an integer.")
        if token_count < 0:
            raise ConfigurationError("token_count must be >= 0.")
        raw_metrics["token_count"] = token_count

    if latency_ms is not None:
        if isinstance(latency_ms, bool) or not isinstance(latency_ms, (int, float)):
            raise ConfigurationError("latency_ms must be a number.")
        if not math.isfinite(latency_ms) or latency_ms < 0:
            raise ConfigurationError("latency_ms must be >= 0.")
        raw_metrics["latency_ms"] = float(latency_ms)

    if cost is not None:
        if isinstance(cost, bool) or not isinstance(cost, (int, float)) or not math.isfinite(cost) or cost < 0:
            raise ConfigurationError("cost must be a number >= 0.")
        raw_metrics["cost"] = float(cost)

    if semantic_risk is not None:
        if (
            isinstance(semantic_risk, bool)
            or not isinstance(semantic_risk, (int, float))
            or not 0.0 <= semantic_risk <= 1.0
        ):
            raise ConfigurationError("semantic_risk must be a number in [0, 1].")
        raw_metrics["semantic_risk"] = float(semantic_risk)

    for name, value in (
        ("prompt_length", prompt_length),
        ("response_length", response_length),
    ):
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ConfigurationError(f"{name} must be an integer >= 0.")
        raw_metrics[name] = value

    if model_name is not None:
        if not isinstance(model_name, str) or not model_name:
            raise ConfigurationError("model_name must be a non-empty string.")
        raw_metrics["model_name"] = model_name

    body: Dict[str, Any] = {
        "source_type": source_type,
        "mode": mode,
        "raw_metrics": raw_metrics,
    }

    if llm_response is not None:
        if not isinstance(llm_response, str):
            raise ConfigurationError("llm_response must be a string.")
        body["llm_response"] = llm_response
    if llm_prompt is not None:
        if not isinstance(llm_prompt, str):
            raise ConfigurationError("llm_prompt must be a string.")
        body["llm_prompt"] = llm_prompt
    if rag_context is not None:
        body["rag_context"] = list(rag_context)
    if documents is not None:
        body["documents"] = [dict(d) for d in documents]
    if metadata is not None:
        body["metadata"] = dict(metadata)
    if extra:
        body.update(dict(extra))

    return body


def _json_or_none(response: httpx.Response) -> Any:
    """Le corps décodé, ou `None` s'il n'est pas du JSON.

    Les routes de vérification répondent toujours du JSON ; un corps
    illisible devient `None`, et le modèle de verdict le traduit en
    « aucune vérification », jamais en échec de vérification.
    """
    try:
        return response.json()
    except (json.JSONDecodeError, ValueError):
        return None


def _parse_govern_response(response: httpx.Response) -> GovernResult:
    """Décode une réponse 2xx en `GovernResult`.

    Une réponse 2xx dont le corps n'est pas du JSON exploitable est une
    `InvalidResponseError`, et non un résultat vide : rendre un résultat
    aux champs tous nuls serait indistinguable d'une mesure complètement
    non effectuée, ce qui est exactement la confusion que ce SDK existe
    pour empêcher.
    """
    request_id = response.headers.get("X-Request-ID")
    try:
        payload = response.json()
    except (json.JSONDecodeError, ValueError) as exc:
        raise InvalidResponseError(
            "The response body is not valid JSON "
            f"({type(exc).__name__}).",
            body=_safe_text(response),
            status_code=response.status_code,
            request_id=request_id,
        ) from exc

    result = GovernResult.from_dict(payload)
    # Le seul entonnoir des réponses REST 2xx, donc le seul endroit où la
    # comparaison doit vivre : `govern()` et `trace()` passent tous deux
    # ici. Avertit, ne bloque pas, et n'altère pas le résultat.
    warn_on_measurement_version(result.audit.measurement_version if result.audit else None)
    if result.request_id is None and request_id:
        # Le contrat déclare `request_id` requis dans le corps. S'il
        # manque, l'en-tête que le middleware pose sur toute réponse est
        # une information réelle, pas une invention.
        result = _with_request_id(result, request_id)
    return result


def _with_request_id(result: GovernResult, request_id: str) -> GovernResult:
    import dataclasses

    return dataclasses.replace(result, request_id=request_id)


def _build_api_error(response: httpx.Response) -> Exception:
    """Construit l'exception correspondant à une réponse d'erreur.

    N'exige **aucune** forme de corps. Le 413 du backend ne porte que
    `error` et `detail` — ni `request_id`, ni `timestamp` —, et un parsing
    qui exigerait quatre clés échouerait là où il doit informer.
    """
    status = response.status_code
    cls = api_error_for_status(status)

    body: Any
    try:
        body = response.json()
    except (json.JSONDecodeError, ValueError):
        body = _safe_text(response)

    error_code: Optional[str] = None
    detail: Any = None
    request_id: Optional[str] = None
    server_timestamp: Optional[str] = None

    if isinstance(body, dict):
        raw_error = body.get("error")
        error_code = raw_error if isinstance(raw_error, str) else None
        detail = body.get("detail")
        raw_rid = body.get("request_id")
        request_id = raw_rid if isinstance(raw_rid, str) else None
        raw_ts = body.get("timestamp")
        server_timestamp = raw_ts if isinstance(raw_ts, str) else None

    if request_id is None:
        # Posé par le middleware sur TOUTE réponse (`app/main.py`), y
        # compris celles dont le corps ne le porte pas.
        request_id = response.headers.get("X-Request-ID")

    message = _error_message(detail) or f"The server responded HTTP {status}."

    return cls(
        message,
        status_code=status,
        error_code=error_code,
        detail=detail,
        request_id=request_id,
        server_timestamp=server_timestamp,
        body=body,
        headers=response.headers,
    )


def _error_message(detail: Any) -> Optional[str]:
    """Un message lisible tiré de `detail`, sans en perdre le contenu."""
    if isinstance(detail, str) and detail:
        return detail
    if isinstance(detail, list) and detail:
        parts: List[str] = []
        for item in detail:
            if isinstance(item, dict):
                field_name = item.get("field")
                msg = item.get("message")
                if field_name or msg:
                    parts.append(f"{field_name}: {msg}")
        if parts:
            return "; ".join(parts)
    return None


def _safe_text(response: httpx.Response) -> str:
    """Le corps en texte, tronqué, pour le diagnostic."""
    try:
        return response.text[:2000]
    except Exception:  # pragma: no cover - corps illisible
        return "<unreadable body>"


# ---------------------------------------------------------------------
# Validation de configuration
# ---------------------------------------------------------------------

def _validate_api_key(api_key: str) -> str:
    if not isinstance(api_key, str) or not api_key.strip():
        raise ConfigurationError("api_key is required and must be a non-empty string.")
    key = api_key.strip()
    if not any(key.startswith(p) for p in KEY_PREFIXES):
        raise ConfigurationError(
            "Invalid api_key format. Expected prefixes: "
            + ", ".join(KEY_PREFIXES)
            + ". Checked locally so that an invalid key consumes no call "
            "and no quota."
        )
    return key


def _validate_base_url(base_url: str) -> str:
    if not isinstance(base_url, str) or not base_url.strip():
        raise ConfigurationError(
            "base_url is required. The SDK assumes no default host, "
            "so every call goes to the environment you chose."
        )
    url = base_url.strip().rstrip("/")
    # Validate with the same parser used for transport. Never echo a URL
    # that might contain credentials or a token in the query string.
    try:
        parsed = httpx.URL(url)
    except (httpx.InvalidURL, ValueError, UnicodeError):
        raise ConfigurationError("Invalid API base URL.") from None
    if (
        not parsed.host
        or parsed.scheme not in ("http", "https")
        or parsed.userinfo
        or any(c in url for c in ("?", "#", "\\"))
        or any(c.isspace() for c in url)
    ):
        raise ConfigurationError("Use an HTTP(S) API base URL without credentials, query or fragment.")
    if parsed.scheme == "http" and parsed.host not in ("localhost", "127.0.0.1", "::1"):
        raise ConfigurationError("HTTPS is required outside localhost, 127.0.0.1 and [::1].")
    return url


def _coerce_timeout(timeout: "httpx.Timeout | float | None") -> httpx.Timeout:
    if timeout is None:
        return _DEFAULT_TIMEOUT
    if isinstance(timeout, httpx.Timeout):
        return timeout
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
        raise ConfigurationError("timeout must be a number or an httpx.Timeout.")
    if not math.isfinite(timeout) or timeout <= 0:
        raise ConfigurationError("timeout must be > 0.")
    return httpx.Timeout(float(timeout))


def _mask_key(api_key: str) -> str:
    """Masque une clé pour l'affichage : préfixe + 4 derniers caractères."""
    for prefix in KEY_PREFIXES:
        if api_key.startswith(prefix):
            return f"{prefix}***{api_key[-4:]}" if len(api_key) > len(prefix) + 4 else f"{prefix}***"
    return "***"
