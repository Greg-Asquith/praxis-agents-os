# apps/api/integrations/google_drive/pins.py

"""Reviewed Drive MCP tools, pinned to the live `tools/list` captured on 2026-12-16."""

from services.integrations.mcp import McpToolPin

DRIVE_MCP_HOST = "drivemcp.googleapis.com"

# Reads take no confirmation: Google confirms only sensitive writes, and a fan-out read
# can't carry one answer across several accounts.
SEARCH_FILES = McpToolPin(
    vendor_name="search_files",
    tool_name="google_drive_search_files",
    input_schema_sha256="d1a39df2c3a3b94994866f5c55922709f4d45ca51c44ba56f76173c375594d62",
    output_schema_sha256="067d6dbbfd165f0d6ae27937975892be8d5cd27464fbd6dff5ac6cc248dbebe2",
    description_sha256="3e3799b6814e3d9bfec72e244261e609747432788b4df7f8894c733c862fad9c",
    read_only=True,
)
LIST_RECENT_FILES = McpToolPin(
    vendor_name="list_recent_files",
    tool_name="google_drive_list_recent_files",
    input_schema_sha256="7a12f742586280774ee2ebbf52f0699cb53cf0709ab75e6bd3c0b32e7259198c",
    output_schema_sha256="f55b6c1282c1f550ddbd4758cb336c69360756bbd4f49d7c5bb0d7a2c6d70277",
    description_sha256="0984b363112779bb27a537e61c5c32961e2cff5460a9706c5cb2584d5e117f3b",
    read_only=True,
)
GET_FILE_METADATA = McpToolPin(
    vendor_name="get_file_metadata",
    tool_name="google_drive_get_file",
    input_schema_sha256="7710f74d3ad87c7a943c21d52e67d28368970b9329b7bbd0dbd73a5682aad913",
    output_schema_sha256="2ad185b55f264047790d185c0ce1e4f4826c018058a8a0aa1d8f013d32b95527",
    description_sha256="3151f1f0acdd648e7361294f21f4c6032e1b03517c7934676ee27299ae78a689",
    read_only=True,
)
GET_FILE_PERMISSIONS = McpToolPin(
    vendor_name="get_file_permissions",
    tool_name="google_drive_get_file",
    input_schema_sha256="2e52b48bfb5d96f02040112b330feb5169f6f051d6e2aaea7715c16444ec56f1",
    output_schema_sha256="3a588faba921c9185e693d865efacb5765f2e159e6fe4e34f4f6f71a5af0a905",
    description_sha256="7045511e87fab6541eec5ec904139c3cb80bdb9e8c44035d1f7e585fe610e24d",
    read_only=True,
)
READ_FILE_CONTENT = McpToolPin(
    vendor_name="read_file_content",
    tool_name="google_drive_read_file",
    input_schema_sha256="d29f146399ea20fdc39f426d6a7f05d032073dcb4bf3512b7ad926cb23422578",
    output_schema_sha256="3dbe9564bca914eba87c749ca14d62c93638a72725e6fece5828d0b8a0a9f6c1",
    description_sha256="c6da1f161b3a75c32ee977e89192700f86b714e6154d728241d4941589d68a5e",
    read_only=True,
)
DOWNLOAD_FILE_CONTENT = McpToolPin(
    vendor_name="download_file_content",
    tool_name="google_drive_read_file",
    input_schema_sha256="e7388c8ae41f130fac66db6da25c01ca7f40f775bdbac04c7bc0339a96b31652",
    output_schema_sha256="74234e98afe7498fb5daf1f36ac2d78acc339464f950703b8c019892f982b90b",
    description_sha256="bc6087b23a740856852cd999f834d430fd676a91fd5ab2c0c7fba193748fcd72",
    read_only=True,
)
# Writes accept Google's confirmation forms; Google asks for some, such as a create in a shared folder.
CREATE_FILE = McpToolPin(
    vendor_name="create_file",
    tool_name="google_drive_create_file",
    input_schema_sha256="7041ef21a0bf6e4eb5aea76c6af477802d008fe2026b4400e54f57cabaf1a219",
    output_schema_sha256="2ad185b55f264047790d185c0ce1e4f4826c018058a8a0aa1d8f013d32b95527",
    description_sha256="4f9c53cd7c74ad7d48f455416262c862da39b14c9101817ba452ec5bac533a13",
    read_only=False,
    accepts_confirmation=True,
)
COPY_FILE = McpToolPin(
    vendor_name="copy_file",
    tool_name="google_drive_copy_file",
    input_schema_sha256="9ca06d0447b56f7547f4d6e71b56c6d2b11918ef431c1782b978f5dc13e583f7",
    output_schema_sha256="2ad185b55f264047790d185c0ce1e4f4826c018058a8a0aa1d8f013d32b95527",
    description_sha256="86a5de803119da951a8af6f3d7f511c12428d54f2b8b4d1c878f1ac5eebb1f88",
    read_only=False,
    accepts_confirmation=True,
)
DRIVE_PINS = (
    SEARCH_FILES,
    LIST_RECENT_FILES,
    GET_FILE_METADATA,
    GET_FILE_PERMISSIONS,
    READ_FILE_CONTENT,
    DOWNLOAD_FILE_CONTENT,
    CREATE_FILE,
    COPY_FILE,
)
