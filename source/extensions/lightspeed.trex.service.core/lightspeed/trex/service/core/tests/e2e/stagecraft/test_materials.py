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

__all__ = ["TestMaterialsService"]

import json
from pathlib import Path
from urllib.parse import quote

from carb.settings import get_settings
from fastapi import FastAPI
from fastmcp import Client, FastMCP
from fastmcp.server.providers.openapi import MCPType, RouteMap
from lightspeed.trex.service.core.routes.stagecraft import StageCraftService
from lightspeed.trex.service.core.routes.stagecraft.assets import AssetReplacementsService
from lightspeed.trex.service.core.routes.stagecraft.materials import MaterialsService
from lightspeed.trex.service.core.saving import AUTO_SAVE_SETTING
from omni.flux.utils.common.api import send_request
from omni.flux.utils.tests.context_managers import open_test_project
from omni.kit.test import AsyncTestCase
from omni.kit.undo import clear_stack, get_undo_stack, undo
from omni.services.core import main
from omni.usd import get_context
from pxr import Gf, Sdf, Usd, UsdGeom, UsdShade

_TEST_PROJECT = "usd/project_example/combined.usda"
_CAPTURE_MATERIAL = "/RootNode/Looks/mat_BC868CE5A075ABB1"
_CAPTURED = "/RootNode/instances/inst_0AB745B8BEE1F16B_0"
_REPLACED = "/RootNode/instances/inst_BAC90CAA733B0859_0"
_PART_NAME = "ref_c89e0497f4ff4dc4a7b70b79c85692da"
_PART = f"{_REPLACED}/{_PART_NAME}"
_CUBE = f"{_PART}/XForms/Root/Cube"
_ROUGHNESS = f"{_CAPTURE_MATERIAL}/Shader.inputs:reflection_roughness_constant"
_OPERATIONS = (
    "get_prim_materials",
    "get_material_inputs",
    "set_material_inputs",
    "create_prim_material",
    "remove_prim_material",
    "set_material_type",
)
_TRANSLUCENT_MATERIAL = """#usda 1.0
(
    defaultPrim = "Looks"
)

def Scope "Looks"
{
    def Material "mat"
    {
        token outputs:mdl:surface.connect = </Looks/mat/Shader.outputs:out>

        def Shader "Shader"
        {
            uniform token info:implementationSource = "sourceAsset"
            uniform asset info:mdl:sourceAsset = @AperturePBR_Translucent.mdl@
            uniform token info:mdl:sourceAsset:subIdentifier = "AperturePBR_Translucent"
            float inputs:ior_constant = 1.5
            token outputs:out
        }
    }
}
"""
_OPAQUE_MATERIAL = _TRANSLUCENT_MATERIAL.replace("AperturePBR_Translucent", "AperturePBR_Opacity")


class TestMaterialsService(AsyncTestCase):
    """Exercise material panel actions and shader inputs through their public routes."""

    async def setUp(self):
        """Serve material and asset routes with auto-save disabled."""
        self.context = get_context("")
        self.services = [
            MaterialsService(context_name=""),
            AssetReplacementsService(context_name=""),
        ]
        for service in self.services:
            main.register_router(router=service.router, prefix=service.prefix)
        self.auto_save_before = get_settings().get_as_bool(AUTO_SAVE_SETTING)
        get_settings().set_bool(AUTO_SAVE_SETTING, False)

    async def tearDown(self):
        """Stop serving routes and restore auto-save."""
        get_settings().set_bool(AUTO_SAVE_SETTING, self.auto_save_before)
        for service in self.services:
            main.deregister_router(router=service.router, prefix=service.prefix)
        self.services = None
        self.context = None

    async def test_discovered_replacement_material_input_changes_the_asset_and_all_placements_in_one_undo(self):
        """A placement's input is written once on the asset, reaches all placements, and one Undo clears it."""
        async with open_test_project(_TEST_PROJECT, context_name=""):
            stage = self.context.get_stage()
            mod = self._use_mod_layer()
            clear_stack()
            before = mod.ExportToString()
            instances_before = list(mod.GetPrimAtPath("/RootNode/instances").nameChildren)

            # Discover through a placed part, then use the material and input paths exactly as returned.
            materials = await send_request("GET", f"/assets/{quote(_PART, safe='')}/materials", raw_response=True)
            self.assertEqual(200, materials.status_code, msg=materials.text)
            material_path = materials.json()["materials"][0]["prim_path"]
            inputs = await send_request("GET", f"/materials/{quote(material_path, safe='')}/inputs", raw_response=True)
            self.assertEqual(200, inputs.status_code, msg=inputs.text)
            roughness = next(
                entry
                for entry in inputs.json()["inputs"]
                if entry["property_path"].endswith(".inputs:reflection_roughness_constant")
            )
            self.assertEqual("float", roughness["type"])
            response = await send_request(
                "PUT", "/materials/inputs", json={"inputs": [[roughness["property_path"], 0.375]]}, raw_response=True
            )
            self.assertEqual(200, response.status_code, msg=response.text)
            self.assertIsNone(response.json())

            # The game reads the asset opinion; no placement-local spec may be created.
            asset_input = (
                "/RootNode/meshes/mesh_BAC90CAA733B0859/"
                f"{_PART_NAME}/XForms/Looks/CubeMaterial/Shader.inputs:reflection_roughness_constant"
            )
            authored = mod.GetAttributeAtPath(asset_input)
            self.assertIsNotNone(
                authored, msg=f"Input: {roughness['property_path']}; mod layer:\n{mod.ExportToString()}"
            )
            self.assertEqual(0.375, authored.default)
            self.assertEqual(instances_before, list(mod.GetPrimAtPath("/RootNode/instances").nameChildren))
            second_input = (
                "/RootNode/instances/inst_BAC90CAA733B0859_1/"
                f"{_PART_NAME}/XForms/Looks/CubeMaterial/Shader.inputs:reflection_roughness_constant"
            )
            self.assertEqual(0.375, stage.GetAttributeAtPath(second_input).Get())

            # A single Undo removes the complete asset override, including new ancestor specs.
            self.assertTrue(undo())
            self.assertEqual(before, mod.ExportToString())

    async def test_get_prim_materials_tells_where_each_material_comes_from_and_what_covers_the_object(self):
        """Each material has its source and type; only a material made under the object is its own, and a parent's
        own material covers it, with or without one of its own."""
        asset_cube = _CUBE.replace(_REPLACED, "/RootNode/meshes/mesh_BAC90CAA733B0859")
        asset_root = asset_cube.rsplit("/", 1)[0]
        game = {"prim_path": _CAPTURE_MATERIAL, "source": "game", "translucent": False}
        own = {"prim_path": f"{asset_cube}/Looks", "source": "project", "translucent": True}
        parent = {"prim_path": f"{asset_root}/Looks", "source": "project", "translucent": False}
        async with open_test_project(_TEST_PROJECT, context_name=""):
            stage = self.context.get_stage()
            self._use_mod_layer()

            async def read(path: str) -> dict:
                response = await send_request("GET", f"/assets/{quote(path, safe='')}/materials", raw_response=True)
                self.assertEqual(200, response.status_code, msg=response.text)
                return response.json()

            async def act(method: str, path: str, body: dict):
                response = await send_request(
                    method, f"/assets/{quote(path, safe='')}/material", json=body, raw_response=True
                )
                self.assertEqual(200, response.status_code, msg=response.text)

            # A captured object draws with the game's shared material and has none of its own.
            self.assertEqual({"materials": [game], "own_material": None, "covered_by": None}, await read(_CAPTURED))
            # A replaced part draws with its file's material.
            file_material = {
                "prim_path": f"{asset_root.rsplit('/', 1)[0]}/Looks/CubeMaterial",
                "source": "asset",
                "translucent": False,
            }
            self.assertEqual(
                {"materials": [file_material], "own_material": None, "covered_by": None}, await read(_CUBE)
            )
            # A material the project assigns to the part that is not under it is not its own: others share it.
            UsdShade.MaterialBindingAPI.Apply(stage.GetPrimAtPath(asset_cube)).Bind(
                UsdShade.Material(stage.GetPrimAtPath(_CAPTURE_MATERIAL))
            )
            self.assertEqual({"materials": [game], "own_material": None, "covered_by": None}, await read(_CUBE))
            # A material of its own, read through a placement, shows with its type.
            await act("POST", _CUBE, {"translucent": True})
            self.assertEqual({"materials": [own], "own_material": own, "covered_by": None}, await read(_CUBE))
            # A parent's collection binding that holds only the part's parent covers neither: it is not reported.
            xforms = stage.GetPrimAtPath(asset_root).GetParent()
            cover = Usd.CollectionAPI.Apply(xforms, "cover")
            cover.CreateExpansionRuleAttr(Usd.Tokens.explicitOnly)
            cover.CreateIncludesRel().AddTarget(asset_root)
            UsdShade.MaterialBindingAPI.Apply(xforms).Bind(
                cover,
                UsdShade.Material(stage.GetPrimAtPath(_CAPTURE_MATERIAL)),
                "cover",
                UsdShade.Tokens.strongerThanDescendants,
            )
            cube_01 = {
                "prim_path": f"{xforms.GetPath()}/AssetImporter/Looks/Cube_01__",
                "source": "asset",
                "translucent": False,
            }
            self.assertEqual(
                {"materials": [own, cube_01], "own_material": None, "covered_by": None}, await read(asset_root)
            )
            # A parent's own material covers the part's own: the parent's shows instead.
            await act("POST", _CUBE.rsplit("/", 1)[0], {"translucent": False})
            self.assertEqual({"materials": [parent], "own_material": own, "covered_by": asset_root}, await read(_CUBE))
            # Without one of its own, the part is still covered.
            await act("DELETE", _CUBE, {})
            self.assertEqual({"materials": [parent], "own_material": None, "covered_by": asset_root}, await read(_CUBE))
            # A binding left on a deleted material of its own is not its own, and the read still answers.
            stage.GetPrimAtPath(asset_cube).GetRelationship("material:binding").SetTargets([f"{asset_cube}/Looks"])
            self.assertEqual({"materials": [parent], "own_material": None, "covered_by": asset_root}, await read(_CUBE))
            # A material read as the prim gives itself, captured or in a model under a covering binding.
            for material, expected in ((_CAPTURE_MATERIAL, game), (f"{_CUBE.rsplit('/', 1)[0]}/Looks", parent)):
                self.assertEqual(
                    {"materials": [expected], "own_material": None, "covered_by": None}, await read(material)
                )

    async def test_get_material_inputs_search_and_textures_keep_only_matching_inputs(self):
        """Every searched word must be in an input's name, label or texture file name; textures picks the kind."""
        url = f"/materials/{quote(_CAPTURE_MATERIAL, safe='')}/inputs"
        async with open_test_project(_TEST_PROJECT, context_name=""):
            for params, expected in (
                # One word from the name, one from the label, in any case.
                ({"search": "reflection AMOUNT"}, ["reflection_roughness_constant"]),
                ({"search": "roughness", "textures": True}, ["reflectionroughness_texture"]),
                ({"search": "roughness", "textures": False}, ["reflection_roughness_constant"]),
                # A texture by the name of its current file.
                ({"search": "bc868ce5a075abb1.dds"}, ["diffuse_texture"]),
                ({"search": "zzz"}, []),
            ):
                with self.subTest(params=params):
                    response = await send_request("GET", url, params=params, raw_response=True)

                    self.assertEqual(200, response.status_code, msg=response.text)
                    names = [entry["property_path"].split(".inputs:")[1] for entry in response.json()["inputs"]]
                    self.assertEqual(expected, names)
            for textures in (True, False):
                with self.subTest(textures=textures):
                    response = await send_request("GET", url, params={"textures": textures}, raw_response=True)

                    kinds = {entry["type"] in ("asset", "string") for entry in response.json()["inputs"]}
                    self.assertEqual({textures}, kinds, msg=response.text)

    async def test_set_material_inputs_refused_writes_nothing(self):
        """A batch outside the mod, or with a boolean or numeric string in a vector, leaves every layer unchanged."""
        color = f"{_CAPTURE_MATERIAL}/Shader.inputs:diffuse_color_constant"
        async with open_test_project(_TEST_PROJECT, context_name=""):
            stage = self.context.get_stage()
            mod = self._use_mod_layer()
            for edit_target, inputs, reason in (
                # The project layer is not a layer the game reads for replacements.
                (stage.GetRootLayer(), [[_ROUGHNESS, 0.25]], "is not the mod layer"),
                # JSON vector components must be numbers, as for the material panel's fields.
                (mod, [[color, [True, 0, 0]]], "valid number"),
                (mod, [[color, ["0.5", 0, 0]]], "valid number"),
            ):
                with self.subTest(inputs=inputs):
                    stage.SetEditTarget(edit_target)
                    before = {layer.identifier: layer.ExportToString() for layer in stage.GetLayerStack()}
                    response = await send_request(
                        "PUT", "/materials/inputs", json={"inputs": inputs}, raw_response=True
                    )
                    self.assertEqual(422, response.status_code, msg=response.text)
                    self.assertIn(reason, response.text)
                    self.assertEqual(
                        before, {layer.identifier: layer.ExportToString() for layer in stage.GetLayerStack()}
                    )

    async def test_material_actions_refuse_what_the_material_menu_does_not_offer(self):
        """Each action the menu does not offer, or outside the mod, answers 422 and leaves every layer unchanged."""
        async with open_test_project(_TEST_PROJECT, context_name=""):
            stage = self.context.get_stage()
            mod = self._use_mod_layer()
            opaque = {"translucent": False}
            cases = (
                # The menu offers a captured object only conversion, and any other object only a material of its own;
                # the root of a replaced model is from the capture too, so the refusal names where its parts take one.
                (
                    "POST",
                    _CAPTURED,
                    "material",
                    mod,
                    opaque,
                    f"{_CAPTURED} is from the capture: convert a captured object's shared materials with "
                    "set_material_type; a replaced model takes a material of its own on its ref_ child or a mesh below "
                    "it",
                ),
                # Removal has no alternative to suggest: the refusal names none.
                ("DELETE", _CAPTURED, "material", mod, {}, f'"{_CAPTURED} is from the capture"'),
                (
                    "PUT",
                    _CUBE,
                    "material-type",
                    mod,
                    opaque,
                    f"{_CUBE} is not from the capture: use create_prim_material",
                ),
                # Conversion with the project's root layer as edit target, which the game does not read, is refused.
                ("PUT", _CAPTURED, "material-type", stage.GetRootLayer(), opaque, "is not the mod layer"),
                # A replaced model's root is from the capture, but its materials have no material file of their own:
                # conversion would change nothing, so it is refused.
                (
                    "PUT",
                    _REPLACED,
                    "material-type",
                    mod,
                    {"translucent": True},
                    f"{_REPLACED} has no opaque material with a material file of its own to convert",
                ),
                # The type is never assumed: a body without it is refused by name, for both actions.
                ("POST", _CUBE, "material", mod, {}, '["body","translucent"]'),
                ("PUT", _CAPTURED, "material-type", mod, {}, '["body","translucent"]'),
            )
            for method, path, action, edit_target, body, reason in cases:
                with self.subTest(method=method, path=path, body=body):
                    stage.SetEditTarget(edit_target)
                    before = {layer.identifier: layer.ExportToString() for layer in stage.GetLayerStack()}
                    undo_steps = len(get_undo_stack())

                    response = await send_request(
                        method, f"/assets/{quote(path, safe='')}/{action}", json=body, raw_response=True
                    )

                    self.assertEqual(422, response.status_code, msg=response.text)
                    self.assertIn(reason, response.text)
                    self.assertEqual(
                        before, {layer.identifier: layer.ExportToString() for layer in stage.GetLayerStack()}
                    )
                    self.assertEqual(undo_steps, len(get_undo_stack()))

    async def test_set_material_type_converts_only_the_materials_of_the_other_type(self):
        """Conversion skips materials already of the requested type, so their captured references and inputs stay."""
        async with open_test_project(_TEST_PROJECT, context_name=""):
            stage = self.context.get_stage()
            mod = self._use_mod_layer()
            url = f"/assets/{quote(_CAPTURED, safe='')}/material-type"
            with self.subTest(already="opaque"):
                # The menu offers no Convert to Opaque for an opaque material: it would drop the captured texture.
                before = mod.ExportToString()

                response = await send_request("PUT", url, json={"translucent": False}, raw_response=True)

                self.assertEqual(422, response.status_code, msg=response.text)
                self.assertIn(f"{_CAPTURED} has no translucent material with a material file of its own", response.text)
                self.assertEqual(before, mod.ExportToString())
                texture = stage.GetAttributeAtPath(f"{_CAPTURE_MATERIAL}/Shader.inputs:diffuse_texture").Get()
                self.assertTrue(texture.resolvedPath.endswith("BC868CE5A075ABB1.dds"), msg=texture)
            with self.subTest(mixed=True):
                # Give the captured object a translucent material and an opaque one, each with a material file of its
                # own, and an opaque one without: only the opaque ones with a file convert, as in the material panel.
                (Path(mod.realPath).parent / "translucent.usda").write_text(_TRANSLUCENT_MATERIAL)
                (Path(mod.realPath).parent / "opaque.usda").write_text(_OPAQUE_MATERIAL)
                prototype = "/RootNode/meshes/mesh_0AB745B8BEE1F16B"
                translucent = UsdShade.Material.Define(stage, "/RootNode/Looks/mat_0123456789ABCDEF")
                translucent.GetPrim().GetReferences().AddReference("./translucent.usda", "/Looks/mat")
                opaque_file = UsdShade.Material.Define(stage, "/RootNode/Looks/opaque_file")
                opaque_file.GetPrim().GetReferences().AddReference("./opaque.usda", "/Looks/mat")
                opaque_plain = UsdShade.Material.Define(stage, "/RootNode/Looks/opaque_plain")
                shader = UsdShade.Shader.Define(stage, "/RootNode/Looks/opaque_plain/Shader")
                shader.SetSourceAsset("AperturePBR_Opacity.mdl", "mdl")
                shader.SetSourceAssetSubIdentifier("AperturePBR_Opacity", "mdl")
                opaque_plain.CreateSurfaceOutput("mdl").ConnectToSource(shader.ConnectableAPI(), "out")
                for name, material in (("translucent", translucent), ("file", opaque_file), ("plain", opaque_plain)):
                    part = UsdGeom.Mesh.Define(stage, f"{prototype}/{name}_part")
                    UsdShade.MaterialBindingAPI.Apply(part.GetPrim()).Bind(material)
                references = mod.GetPrimAtPath(translucent.GetPath()).referenceList.GetAddedOrExplicitItems()
                plain_before = mod.GetPrimAtPath(opaque_plain.GetPath()).GetAsText()

                response = await send_request("PUT", url, json={"translucent": True}, raw_response=True)

                self.assertEqual(200, response.status_code, msg=response.text)
                for converted in (_CAPTURE_MATERIAL, opaque_file.GetPath()):
                    shader = UsdShade.Material(stage.GetPrimAtPath(converted)).ComputeSurfaceSource("mdl")[0]
                    self.assertEqual("AperturePBR_Translucent", shader.GetSourceAssetSubIdentifier("mdl"))
                prim_spec = mod.GetPrimAtPath(translucent.GetPath())
                self.assertEqual(references, prim_spec.referenceList.GetAddedOrExplicitItems())
                self.assertEqual(
                    1.5, stage.GetAttributeAtPath(f"{translucent.GetPath()}/Shader.inputs:ior_constant").Get()
                )
                # The opaque material without a file of its own is left as it is.
                self.assertEqual(plain_before, mod.GetPrimAtPath(opaque_plain.GetPath()).GetAsText())

    async def test_material_tools_list_schemas_and_return_success_without_material_payloads(self):
        """The MCP tools fit the description limit, answer no payload, and write the requested material type."""
        application = FastAPI()
        stagecraft = StageCraftService(context_name="")
        application.include_router(stagecraft.router, prefix=stagecraft.prefix)
        server = FastMCP("materials")
        server.mount(
            FastMCP.from_fastapi(application, route_maps=[RouteMap(pattern=r".*", mcp_type=MCPType.TOOL)]),
            namespace="remix",
        )
        async with open_test_project(_TEST_PROJECT, context_name=""):
            self._use_mod_layer()
            # Exercise the same OpenAPI-to-MCP conversion the server exposes.
            async with Client(server) as client:
                tools = {tool.name: tool for tool in await client.list_tools()}
                for operation in _OPERATIONS:
                    tool = tools[f"remix_{operation}"]
                    self.assertLessEqual(len(tool.description or ""), 2048)
                    self.assertNotIn('"pattern"', json.dumps(tool.input_schema))
                # The MCP client sends no body when an optional body field is left out, so the type must be required.
                for operation in ("create_prim_material", "set_material_type"):
                    with self.subTest(required=operation):
                        self.assertIn("translucent", tools[f"remix_{operation}"].input_schema.get("required", []))
                asset_cube = _CUBE.replace(_REPLACED, "/RootNode/meshes/mesh_BAC90CAA733B0859")
                file_material = f"{asset_cube.rsplit('/Root/', 1)[0]}/Looks/CubeMaterial"
                for operation, path, body, bound_prim, material_root, shader_name in (
                    (
                        "create_prim_material",
                        _CUBE,
                        {"translucent": False},
                        asset_cube,
                        asset_cube,
                        "AperturePBR_Opacity",
                    ),
                    # Remove deletes the cube's own material and gives it its file's material back.
                    ("remove_prim_material", _CUBE, {}, asset_cube, file_material, "AperturePBR_Opacity"),
                    (
                        "set_material_type",
                        _CAPTURED,
                        {"translucent": True},
                        _CAPTURED,
                        _CAPTURE_MATERIAL,
                        "AperturePBR_Translucent",
                    ),
                ):
                    result = await client.call_tool(f"remix_{operation}", {"prim_path": path, **body})
                    self.assertFalse(result.is_error)
                    self.assertEqual({"result": None}, json.loads(result.content[0].text))
                    stage = self.context.get_stage()
                    material = UsdShade.MaterialBindingAPI(stage.GetPrimAtPath(bound_prim)).ComputeBoundMaterial()[0]
                    shader = material.ComputeSurfaceSource("mdl")[0]
                    self.assertTrue(material.GetPath().HasPrefix(material_root), msg=material.GetPath())
                    self.assertEqual(shader_name, shader.GetSourceAssetSubIdentifier("mdl"))
                self.assertFalse(stage.GetPrimAtPath(f"{asset_cube}/Looks").IsValid())

    async def test_set_material_inputs_typed_json_values_store_their_usd_types(self):
        """JSON integers, booleans and integer color components are written with the input's USD type, and a texture
        pair from get_material_textures is taken back unchanged in shape."""
        async with open_test_project(_TEST_PROJECT, context_name=""):
            mod = self._use_mod_layer()
            cases = (
                ("diffuse_color_constant", [1, 0, 0], Sdf.ValueTypeNames.Color3f, Gf.Vec3f(1, 0, 0)),
                ("enable_emission", True, Sdf.ValueTypeNames.Bool, True),
                ("sprite_sheet_fps", 24, Sdf.ValueTypeNames.Int, 24),
            )

            # JSON integer color components, a boolean and an integer travel through the public route together.
            response = await send_request(
                "PUT",
                "/materials/inputs",
                json={"inputs": [[f"{_CAPTURE_MATERIAL}/Shader.inputs:{name}", value] for name, value, _, _ in cases]},
                raw_response=True,
            )

            self.assertEqual(200, response.status_code, msg=response.text)
            for name, _, value_type, expected in cases:
                attribute = mod.GetAttributeAtPath(f"{_CAPTURE_MATERIAL}/Shader.inputs:{name}")
                self.assertEqual(value_type, attribute.typeName)
                self.assertEqual((expected, type(expected)), (attribute.default, type(attribute.default)))

            # get_material_textures' [shader input path, file] pairs are set_material_inputs' pairs, with a new file.
            textures = f"/assets/{quote(_CAPTURE_MATERIAL, safe='')}/textures"
            pairs = (await send_request("GET", textures, raw_response=True)).json()["textures"]
            diffuse = next(pair for pair in pairs if pair[0].endswith(".inputs:diffuse_texture"))
            ingested = Path(mod.realPath).parent / "sources/textures/ingested/16px_Diffuse.dds"
            response = await send_request(
                "PUT", "/materials/inputs", json={"inputs": [[diffuse[0], str(ingested)]]}, raw_response=True
            )
            self.assertEqual(200, response.status_code, msg=response.text)
            pairs = (await send_request("GET", textures, raw_response=True)).json()["textures"]
            written = next(file for path, file in pairs if path == diffuse[0])
            self.assertEqual(ingested.resolve(), Path(written).resolve())

    def _use_mod_layer(self) -> Sdf.Layer:
        """Make the mod layer the edit target, as opening a project in the Toolkit does."""
        stage = self.context.get_stage()
        mod = Sdf.Layer.FindOrOpen(stage.GetRootLayer().ComputeAbsolutePath("replacements.usda"))
        stage.SetEditTarget(Usd.EditTarget(mod))
        return mod
