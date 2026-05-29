from mcp.server.fastmcp import FastMCP
import db_connect
import docker_manage

mcp = FastMCP()
manager = docker_manage.DockerManager()


@mcp.tool("create_sandbox", "Create a new sandbox environment")
def create_sandbox():
    try:
        sandbox_id, port = manager.create_sandbox()
        return {"ok": True, "sandbox_id": sandbox_id, "port": port}
    except RuntimeError as e:
        return {"ok": False, "error": str(e)}


@mcp.tool("execute_query", "Execute a SQL query in a sandbox environment")
def execute_query(sandbox_id: str, query: str):
    try:
        db = db_connect.DBConnect(**manager.get_database_config(sandbox_id))
        columns, rows, metadata = db.execute(query)
        return {"ok": True, "columns": columns, "rows": rows, **metadata}
    except (ValueError, db_connect.DBExecutionError) as e:
        return {"ok": False, "error": str(e)}


@mcp.tool("execute_script", "Execute a multi-statement SQL script in a sandbox")
def execute_script(sandbox_id: str, script: str):
    try:
        db = db_connect.DBConnect(**manager.get_database_config(sandbox_id))
        return db.execute_script(script)
    except (ValueError, db_connect.DBExecutionError) as e:
        return {"ok": False, "error": str(e)}


@mcp.tool("describe_schema", "Describe tables, columns, indexes, and foreign keys")
def describe_schema(sandbox_id: str):
    try:
        db = db_connect.DBConnect(**manager.get_database_config(sandbox_id))
        return {"ok": True, **db.describe_schema()}
    except (ValueError, db_connect.DBExecutionError) as e:
        return {"ok": False, "error": str(e)}


@mcp.tool("export_dump", "Export sandbox schema and data as a SQL dump")
def export_dump(
    sandbox_id: str,
    include_schema: bool = True,
    include_data: bool = True,
    max_rows_per_table: int = 10000,
):
    try:
        db = db_connect.DBConnect(**manager.get_database_config(sandbox_id))
        return db.export_dump(
            include_schema=include_schema,
            include_data=include_data,
            max_rows_per_table=max_rows_per_table,
        )
    except (ValueError, db_connect.DBExecutionError) as e:
        return {"ok": False, "error": str(e)}


@mcp.tool("list_sandboxes", "List all active sandboxes")
def list_sandboxes():
    return manager.list_sandboxes()


@mcp.tool("remove_sandbox", "Remove a sandbox environment")
def remove_sandbox(sandbox_id: str):
    success = manager.remove_sandbox(sandbox_id)
    return {"success": success}


def main():
    mcp.run()


if __name__ == "__main__":
    main()
