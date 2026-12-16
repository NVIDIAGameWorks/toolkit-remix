# Using the REST API

The RTX Remix REST API allows users to send and receive information to and from the Toolkit respectively, as well as
trigger actions in the Toolkit (such as starting the ingestion of a given file, etc.) via HTTP requests.

## Finding the Documentation

The documentation for the Remix Toolkit REST API can be accessed in two different ways: **Live**, and **Static**.

To view the list of endpoints exposed by the RTX Remix Toolkit REST API, follow these instructions:

### Live Documentation:

The live documentation is generated when the Remix Toolkit starts up and gives the ability to test the various endpoints
seamlessly directly from the documentation itself.

1) Start the Remix Toolkit
2) Visit the following website in your web browser: [`http://127.0.0.1:8011/docs#/`](http://127.0.0.1:8011/docs#/) or [
   `http://localhost:8011/docs#/`](http://localhost:8011/docs#/)

   **_NOTE: The 2 websites are equivalent and can be used interchangeably_**

   The URLs above use the default REST API base URL: host `127.0.0.1` and port `8011`. The base URL is controlled by
   the Kit settings `/exts/omni.services.transport.server.http/host` and
   `/exts/omni.services.transport.server.http/port`. If either setting is changed before startup, update the
   documentation URL to match the configured host/IP and port.

   For example, to keep the default host and move the REST API to port `9000`, start the Toolkit with:

   ```bash
   ./lightspeed.app.trex.bat --/exts/omni.services.transport.server.http/port=9000
   ```

### Static Documentation:

The static documentation doesn't require the Remix Toolkit to be installed and running.

1) Visit the [`API documentation page`](./learning-restapi-docs.html)

## Understanding the Documentation

When opening the documentation website, you will be greeted with a list of available endpoints. Every row is a unique
endpoint (HTTP Verb + URL) with a unique purpose.

Clicking on said row will reveal more information about the endpoint, including the expected path parameters,
query parameters, request body, etc.

![REST API Documentation](../data/images/remix-toolkitinterface-restapi-overview.png)

### Endpoint Versioning

Each RTX Remix endpoint has its own set of versions. If `Accept` does not specify a version, the API uses the latest
version for that endpoint. To select a specific version, send an `Accept` header in this format:

```text
application/lightspeed.remix.service+json; version=1.0
```

If the endpoint does not support the requested version, the API returns HTTP 406 and lists the available versions.
A new version of an endpoint deprecates its older versions. The older versions continue to work, but their successful
responses have the `Deprecation: true` header. In Swagger UI, expand **Responses** and find the media type dropdown under
**Successful Response**. The dropdown lists the available versions for that endpoint. These rules do not apply to the
built-in `omni.services` endpoints, which use plain JSON.

A new version can use a different path or operation ID. It can also replace more than one endpoint.
Each path uses the latest version available on that path. If the requested version uses a different path,
the API returns HTTP 406 and gives that path. In Swagger UI, the description of the deprecated operation gives
the latest path. The deprecated operation ID ends with its version, for example `_v1_0`.

For example, version `2.0` of `POST /stagecraft/assets/import` replaces the model and material queue operations.
See [Appending an asset in the RTX Remix Toolkit from Blender](../tutorials/tutorial-restapi.md#appending-an-asset-in-the-rtx-remix-toolkit-from-blender)
for the request and the job status checks.

## Testing the Endpoints

Endpoints can be easily tested directly in the documentation. To do so, follow these instructions:

1) Expand the endpoint you would like to test
2) Click the `Try it now` button
3) Fill in any required parameters/body
4) Click the `Execute` button
5) In the `Responses` section, look for the `Server response` subsection.
6) You should see a response `Code` and `Details` for the request you sent in the previous step.

![REST API Response](../data/images/remix-toolkitinterface-restapi-request.png)

***
<sub> Need to leave feedback about the RTX Remix Documentation?  [Click here](https://github.com/NVIDIAGameWorks/rtx-remix/issues/new?assignees=nvdamien&labels=documentation%2Cfeedback%2Ctriage&projects=&template=documentation_feedback.yml&title=%5BDocumentation+feedback%5D%3A+) </sub>
