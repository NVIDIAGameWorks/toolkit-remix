"""
* SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
* SPDX-License-Identifier: Apache-2.0
*
* Licensed under the Apache License, Version 2.0 (the "License");
* you may not use this file except in compliance with the License.
* You may obtain a copy of the License at
*
* https://www.apache.org/licenses/LICENSE-2.0
*
* Unless required by applicable law or agreed to in writing, software
* distributed under the License is distributed on an "AS IS" BASIS,
* WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
* See the License for the specific language governing permissions and
* limitations under the License.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Coroutine, Iterable
from copy import copy
from email.message import Message
from types import MethodType
from typing import Any, NamedTuple, cast
from urllib.request import parse_http_list

from fastapi import FastAPI, Request
from fastapi.datastructures import DefaultPlaceholder
from fastapi.openapi.utils import get_openapi
from fastapi.routing import (
    APIRoute,
    APIRouter,
    RouteContext,
    _get_scope_effective_route_context,
    _iter_routes_with_context,
)
from fastapi.types import DecoratedCallable
from starlette._utils import get_route_path
from starlette.datastructures import Headers
from starlette.responses import JSONResponse, Response
from starlette.routing import Match
from starlette.types import ASGIApp, Receive, Scope, Send

__all__ = ["VersionedAPIRouter", "init_versioning"]

_Version = tuple[int, int]
_VERSION_ATTRIBUTE = "version"
_REPLACES_ATTRIBUTE = "replaces"
# Name-based marker, so routes from a module before a reload still count as versioned.
_ROUTE_MARKER = "flux_versioned_route"
_VERSION_FORMAT = re.compile(r"([0-9]+)\.([0-9]+)")
_REQUEST_VERSION = "flux.request_version"
_LATEST_VERSION = "flux.latest_version"
_VERSION_ERROR = "flux.version_error"
_VENDOR_MEDIA_TYPE = "flux.vendor_media_type"
_JSON_MEDIA_TYPE = "application/json"


class _VersionedPath(NamedTuple):
    """Store the OpenAPI metadata for one versioned route."""

    mounted_path: str
    version: _Version
    media_type: str
    operation_id: str


def _version_label(version: _Version) -> str:
    return f"{version[0]}.{version[1]}"


def _media_type(vendor: str, version: _Version) -> str:
    return f"{vendor}; version={_version_label(version)}"


class VersionedAPIRoute(APIRoute):
    """Select a version after the path and method match."""

    flux_versioned_route = True

    def __init__(self, path: str, endpoint: Callable[..., Any], **kwargs: Any) -> None:
        self.version: _Version = getattr(endpoint, _VERSION_ATTRIBUTE, (1, 0))
        self.replaces: tuple[str, ...] = getattr(endpoint, _REPLACES_ATTRIBUTE, ())
        super().__init__(path, endpoint, **kwargs)

    def matches(self, scope: Scope) -> tuple[Match, Scope]:
        """Keep FastAPI's path and method matches before selecting a version."""
        match, child_scope = super().matches(scope)
        if match != Match.FULL:
            return match, child_scope

        requested = scope.get(_REQUEST_VERSION)
        # FastAPI keeps the full path in the context for each router inclusion.
        context = _get_scope_effective_route_context(scope)
        path = context.path_format if context is not None and context.original_route is self else self.path_format
        # Scan the live app routes in O(n) per match. Add an index if the scan becomes slow.
        entries = []
        for original, included in _iter_routes_with_context(scope["app"].routes):
            if hasattr(original, _ROUTE_MARKER):
                entries.append((cast(VersionedAPIRoute, original), original if included is None else included))
        keys = _endpoint_keys([(route, effective_route.path_format) for route, effective_route in entries])
        method = scope["method"]
        versions = [
            (route.version, effective_route)
            for route, effective_route in entries
            if method in route.methods and keys[effective_route.path_format, method] == keys[path, method]
        ]
        local = {version for version, route in versions if route.path_format == path}
        if requested in local:
            if requested != self.version:
                return Match.NONE, {}
        # Without a version that this path has, the latest version on this path answers.
        elif self.version != max(local):
            return Match.NONE, {}
        elif moved_routes := [route for version, route in versions if version == requested]:
            request_path = get_route_path(scope)
            if any(route.path_regex.match(request_path) for route in moved_routes):
                return Match.NONE, {}
            other_paths = sorted({route.path_format for route in moved_routes})
            child_scope[_VERSION_ERROR] = (
                f"Version {_version_label(requested)} of this endpoint uses the "
                f"{'path' if len(other_paths) == 1 else 'paths'} {', '.join(other_paths)}"
            )
        elif requested is not None:
            available = ", ".join(_version_label(version) for version in sorted({version for version, _ in versions}))
            child_scope[_VERSION_ERROR] = (
                f"Version {_version_label(requested)} is not available for this endpoint. Available versions: {available}"
            )
        child_scope[_LATEST_VERSION] = max(version for version, _ in versions)
        return match, child_scope

    async def handle(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Return HTTP 406 when the endpoint has no matching version."""
        if detail := scope.get(_VERSION_ERROR):
            response = JSONResponse({"detail": detail}, status_code=406, headers={"Vary": "Accept"})
            await response(scope, receive, send)
        else:
            await super().handle(scope, receive, send)

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        """Set response headers for the selected API version."""
        handler = super().get_route_handler()

        async def versioned_handler(request: Request) -> Response:
            response = await handler(request)
            response.headers.add_vary_header("Accept")
            if self.version != request.scope.get(_LATEST_VERSION, self.version):
                # RFC 9745 wants a deprecation date. Add a date to `set_api_version` when a sunset policy exists.
                response.headers["deprecation"] = "true"
            vendor = request.scope.get(_VENDOR_MEDIA_TYPE)
            if vendor and response.headers.get("content-type") == _JSON_MEDIA_TYPE:
                response.headers["content-type"] = _media_type(vendor, self.version)
            return response

        return versioned_handler


class VersionedAPIRouter(APIRouter):
    """Register routes that support API versions."""

    def add_api_route(self, path: str, endpoint: Callable[..., Any], **kwargs: Any) -> None:
        """Register a versioned route, also without a decorator, unless the caller gives a route class."""
        kwargs["route_class_override"] = kwargs.get("route_class_override") or VersionedAPIRoute
        super().add_api_route(path, endpoint, **kwargs)

    @staticmethod
    def set_api_version(
        version: _Version, replaces: Iterable[str] = ()
    ) -> Callable[[DecoratedCallable], DecoratedCallable]:
        """Set the endpoint version before the router registers the route.

        Args:
            version: The major and minor version of the endpoint.
            replaces: The operation IDs of other endpoints that this version replaces. Their routes with the same
                method become older versions of this endpoint, under any router prefix. Use it when the new version
                changes the operation ID, or when it takes the place of more than one endpoint.

        Raises:
            ValueError: The version is not two non-negative integers, or `replaces` is not operation IDs.
        """
        if (
            not isinstance(version, tuple)
            or len(version) != 2
            or any(not isinstance(part, int) or isinstance(part, bool) or part < 0 for part in version)
        ):
            raise ValueError("API version must be a tuple of two non-negative integers")
        message = "Replaced endpoints must be a collection of operation IDs"
        # A single string is iterable too, but it is one operation ID, not a collection of them.
        if isinstance(replaces, str):
            raise ValueError(message)
        try:
            entries = iter(replaces)
        except TypeError as error:
            raise ValueError(message) from error
        replaced = tuple(entries)
        if any(not isinstance(item, str) or not item for item in replaced):
            raise ValueError(message)

        def decorator(endpoint: DecoratedCallable) -> DecoratedCallable:
            target = endpoint.__func__ if isinstance(endpoint, MethodType) else endpoint
            setattr(target, _VERSION_ATTRIBUTE, version)
            setattr(target, _REPLACES_ATTRIBUTE, replaced)
            return endpoint

        return decorator


class VersioningMiddleware:
    """Read the API version from the vendor media type in Accept."""

    def __init__(self, app: ASGIApp, vendor_media_type: str) -> None:
        self.app = app
        self.vendor_media_type = vendor_media_type

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            scope[_VENDOR_MEDIA_TYPE] = self.vendor_media_type
            try:
                scope[_REQUEST_VERSION] = _parse_accept(Headers(scope=scope).get("accept", ""), self.vendor_media_type)
            except ValueError as error:
                await JSONResponse({"detail": str(error)}, status_code=400)(scope, receive, send)
                return
        await self.app(scope, receive, send)


def _parse_accept(header: str, vendor: str) -> _Version | None:
    """Return the version of the vendor range with the highest nonzero quality.

    Raises:
        ValueError: The selected range has a malformed version.
    """
    highest_quality = 0.0
    version = None
    vendor = vendor.lower()
    for media_range in parse_http_list(header):
        if media_range.partition(";")[0].strip().lower() != vendor:
            continue
        message = Message()
        message["Content-Type"] = media_range
        try:
            quality = float(message.get_param("q", "1"))
        except (TypeError, ValueError):
            continue
        if highest_quality < quality <= 1:
            highest_quality = quality
            version = message.get_param("version")

    if version is None:
        return None
    match = _VERSION_FORMAT.fullmatch(version) if isinstance(version, str) else None
    error = "Version should be in <major>.<minor> format"
    if match is None:
        raise ValueError(error)
    try:
        return int(match[1]), int(match[2])
    except ValueError as exc:
        raise ValueError(error) from exc


def _endpoint_key(route: APIRoute, path: str) -> tuple[str, str]:
    if route.operation_id:
        return route.operation_id, path.removesuffix(route.path_format)
    return "", path


def _endpoint_keys(routes: Iterable[tuple[APIRoute, str]]) -> dict[tuple[str, str], tuple[str, str, str]]:
    """
    Identify the endpoint that each mounted path and method is a version of.

    Versions of one endpoint share the method and the path, or the operation ID under one router prefix. A version can
    use another path, for example to move a path parameter into the body. The first route on a path gives the key for
    that path and method. A route that `replaces` operation IDs joins their endpoints for its methods, under any
    router prefix and also through a chain of replacements.

    Args:
        routes: Each versioned route as it was registered, with its mounted path.

    Returns:
        For each mounted path and method, the method and the key of its endpoint. Equal values are one endpoint.
    """
    keys: dict[tuple[str, str], tuple[str, str, str]] = {}
    by_operation: dict[tuple[str, str], list[tuple[str, str, str]]] = {}
    replacements = []
    for route, path in routes:
        for method in route.methods:
            key = keys.setdefault((path, method), (method, *_endpoint_key(route, path)))
            if route.operation_id:
                by_operation.setdefault((route.operation_id, method), []).append(key)
            replacements.extend((key, operation_id, method) for operation_id in getattr(route, _REPLACES_ATTRIBUTE, ()))

    # Union-find over the keys: a replacement joins two endpoints, whatever other replacements joined before.
    parents: dict[tuple[str, str, str], tuple[str, str, str]] = {}

    def find(key: tuple[str, str, str]) -> tuple[str, str, str]:
        while key in parents:
            key = parents[key]
        return key

    for key, operation_id, method in replacements:
        for replaced in by_operation.get((operation_id, method), ()):
            if (root := find(replaced)) != (new_root := find(key)):
                parents[root] = new_root
    return {location: find(key) for location, key in keys.items()}


def _versioned_openapi(app: FastAPI, vendor: str) -> dict[str, Any]:
    routes = []
    versioned_paths: dict[str, _VersionedPath] = {}
    versioned_routes = []
    for original, context in _iter_routes_with_context(app.routes):
        if not hasattr(original, _ROUTE_MARKER):
            routes.append(RouteContext(original, context))
            continue

        original = cast(VersionedAPIRoute, original)
        effective_route = original if context is None else context
        mounted_path = effective_route.path_format
        # A hidden route can supply the first group key for this path and method.
        versioned_routes.append((original, mounted_path))

        # Use a unique path key and operation ID so FastAPI generates a schema for every version without a warning.
        route = copy(effective_route)
        key = f"versioned-route:{len(versioned_paths)}"
        media_type = _media_type(vendor, original.version)
        operation_id = route.operation_id or route.unique_id
        versioned_paths[key] = _VersionedPath(mounted_path, original.version, media_type, operation_id)
        route.path_format = key
        route.operation_id = key
        response_class = route.response_class
        if isinstance(response_class, DefaultPlaceholder):
            response_class = response_class.value
        if response_class.media_type == _JSON_MEDIA_TYPE:
            route.response_class = cast(
                "type[Response]", type("VersionedJSONResponse", (response_class,), {"media_type": media_type})
            )
        routes.append(route if context is None else RouteContext(original, route))

    schema = get_openapi(
        title=app.title,
        version=app.version,
        openapi_version=app.openapi_version,
        summary=app.summary,
        description=app.description,
        terms_of_service=app.terms_of_service,
        contact=app.contact,
        license_info=app.license_info,
        routes=routes,
        webhooks=app.webhooks.routes,
        tags=app.openapi_tags,
        servers=app.servers,
        separate_input_output_schemas=app.separate_input_output_schemas,
        external_docs=app.openapi_external_docs,
    )
    endpoint_keys = _endpoint_keys(versioned_routes)
    paths = {}
    endpoints = {}
    for key, methods in schema["paths"].items():
        if key not in versioned_paths:
            paths.setdefault(key, {}).update(methods)
            continue
        entry = versioned_paths[key]
        paths.setdefault(entry.mounted_path, {})
        for method, operation in methods.items():
            operation["operationId"] = entry.operation_id
            if body := operation.get("requestBody"):
                content = body.get("content", {})
                if _JSON_MEDIA_TYPE in content:
                    body["content"] = {entry.media_type: content.pop(_JSON_MEDIA_TYPE), **content}
            endpoint = endpoint_keys[entry.mounted_path, method.upper()]
            endpoints.setdefault((endpoint, method), []).append((entry.version, entry.mounted_path, operation))

    for (_, method), versions in endpoints.items():
        versions.sort(key=lambda item: item[0], reverse=True)
        latest_version, latest_path, _ = versions[0]
        shown = {}
        for version, path, operation in versions:
            if path in shown:
                _append_version(shown[path], operation)
                continue
            # The latest version on each path gives the operation for that path.
            shown[path] = paths[path][method] = operation
            if version < latest_version:
                operation["operationId"] = f"{operation['operationId']}_v{version[0]}_{version[1]}"
                operation["deprecated"] = True
                _append_note(
                    operation,
                    f"**Deprecated:** version {_version_label(latest_version)} of this endpoint uses "
                    f"`{method.upper()} {latest_path}`.",
                )

    schema["paths"] = paths
    return schema


def _append_version(latest: dict[str, Any], older: dict[str, Any]) -> None:
    if body := older.get("requestBody"):
        if "requestBody" in latest:
            _append_content(latest["requestBody"], body)
        else:
            latest["requestBody"] = {**body, "required": False}
    for status, response in older["responses"].items():
        if status in latest["responses"]:
            _append_content(latest["responses"][status], response)
        else:
            latest["responses"][status] = response


def _append_note(operation: dict[str, Any], note: str) -> None:
    operation["description"] = f"{operation['description']}\n\n{note}" if operation.get("description") else note


def _append_content(latest: dict[str, Any], older: dict[str, Any]) -> None:
    if content := older.get("content"):
        target = latest.setdefault("content", {})
        for media_type, entry in content.items():
            target.setdefault(media_type, entry)


def init_versioning(app: FastAPI, vendor_media_type: str) -> None:
    """Install version selection and the versioned OpenAPI schema on this app.

    Only the first call adds middleware, before the app starts. Later calls reset the schema but keep the first
    vendor media type.
    """
    if not hasattr(app.state, "flux_vendor_media_type"):
        app.add_middleware(VersioningMiddleware, vendor_media_type=vendor_media_type)
        app.state.flux_vendor_media_type = vendor_media_type
    vendor = app.state.flux_vendor_media_type
    app.openapi_schema = None

    def openapi() -> dict[str, Any]:
        if app.openapi_schema is None:
            app.openapi_schema = _versioned_openapi(app, vendor)
        return app.openapi_schema

    app.openapi = openapi
