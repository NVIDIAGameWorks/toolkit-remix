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

import os

import carb
from lightspeed.layer_manager.core import LayerManagerCore, LayerType
from omni.flux.job_queue.core.models import UsageSnapshot
from omni.flux.utils.common.path_utils import get_local_path
from omni.usd import get_context_from_stage
from pxr import Ar, Sdf, Tf, UsdUtils

__all__ = ("get_usage_snapshot",)


async def get_usage_snapshot() -> UsageSnapshot:
    """Inventory USD usage for job cleanup.

    Read the layers that open stages compose, their muted layers, and the files that these layers refer to.
    Do not read disconnected USD files or undo history. The scan runs on the UI loop without an await.
    Skip the capture layer. Read other layers in the capture folder if a project layer refers to them or a stage
    mutes them.

    Returns:
        Folders that contain files in use, and verified project roots that permit removal of unused published outputs.
        An incomplete read returns no verified roots.
    """
    used, roots, complete = set(), set(), True
    for stage in UsdUtils.StageCache.Get().GetAllStages():
        if not (context := get_context_from_stage(stage)):
            continue
        if root := stage.GetRootLayer().realPath:
            roots.add(os.path.dirname(root))
        layers = {layer.identifier: layer for layer in stage.GetUsedLayers()}
        capture = LayerManagerCore(context.get_name()).get_layer_of_type(LayerType.capture)
        capture_folder = None
        if capture and capture.realPath:
            capture_folder = os.path.dirname(os.path.normcase(os.path.normpath(capture.realPath)))
            capture_folder = os.path.join(capture_folder, "")
        seen = set()
        # The stage does not compose a muted layer, but the project keeps it.
        pending = [stage.GetRootLayer().identifier, *stage.GetMutedLayers()]
        pending += [
            name
            for name, layer in layers.items()
            if not (capture_folder and os.path.normcase(os.path.normpath(layer.realPath)).startswith(capture_folder))
        ]
        while pending:
            identifier = pending.pop()
            if identifier in seen:
                continue
            seen.add(identifier)
            read_error = None
            try:
                layer = layers.get(identifier) or Sdf.Layer.FindOrOpen(identifier)
            except Tf.ErrorException as error:
                layer = None
                read_error = error
            if not layer:
                # A missing file has no outgoing references. The referring layer already protects its folder.
                if not _is_missing_local_layer(identifier):
                    complete = False
                    reason = f": {read_error}" if read_error is not None else ""
                    carb.log_warn(f"Cannot read {identifier} for job cleanup{reason}")
                continue
            if layer == capture:
                continue
            sublayers, references, payloads = UsdUtils.ExtractExternalReferences(layer.identifier)
            used.add(layer.realPath)
            # An internal reference has an empty path. It has no file to read.
            composition = set(filter(None, layer.GetCompositionAssetDependencies()))
            resolved = {
                path: layer.ComputeAbsolutePath(path)
                for path in composition.union(sublayers, references, payloads)
                if path
            }
            used.update(resolved.values())
            # A muted layer or an inactive prim can refer to layers that the stage does not compose.
            pending.extend(resolved[path] for path in composition)
    # The queue removes folders, so the folder of each file is sufficient. A project holds its files in few folders.
    # An unread layer can refer to a published output, so no project folder is verified.
    return UsageSnapshot.from_urls(map(os.path.dirname, used), roots if complete else ())


def _is_missing_local_layer(identifier: str) -> bool:
    """Return whether the local file for a layer identifier does not exist."""
    path, _arguments = Sdf.Layer.SplitIdentifier(identifier)
    if Ar.IsPackageRelativePath(path):
        path, _inner_path = Ar.SplitPackageRelativePathOuter(path)
    local_path = get_local_path(path)
    if local_path is None:
        return False
    try:
        local_path.stat()
    except (FileNotFoundError, NotADirectoryError):
        return True
    except OSError:
        # An inaccessible path is not proof that the file is absent.
        return False
    return False
