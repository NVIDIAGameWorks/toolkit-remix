"""
* SPDX-FileCopyrightText: Copyright (c) 2025 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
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

import importlib.util
import os
import sys

if (spec := importlib.util.find_spec("pygit2")) and spec.origin:
    # Fix pygit2 DLL loading on Windows Python 3.8+
    if sys.platform == "win32":
        os.add_dll_directory(os.path.dirname(spec.origin))
    # Kit's importer matches dist-info folders by exact spelling, so `version("email-validator")` misses
    # `email_validator-*.dist-info` and pydantic's EmailStr check fails. The stdlib finder normalizes names;
    # imports still resolve through Kit's importer first.
    _prebundle = os.path.dirname(os.path.dirname(spec.origin))
    if _prebundle not in sys.path:
        sys.path.append(_prebundle)
    # pip --target puts console scripts in the prebundle's `bin`. Like a venv's Scripts folder, it goes on PATH for
    # tools that start them.
    _bin = os.path.join(_prebundle, "bin")
    _path = os.environ.get("PATH", "")
    if _bin not in _path.split(os.pathsep):
        os.environ["PATH"] = f"{_path}{os.pathsep}{_bin}" if _path else _bin
    # pydantic-monty runs the first `monty` worker it finds, checking MONTY_BIN before Python's script folders and
    # PATH. A worker from another Monty install fails every code-mode block or runs a different sandbox, so name ours.
    os.environ["MONTY_BIN"] = os.path.join(_bin, "monty.exe" if sys.platform == "win32" else "monty")
