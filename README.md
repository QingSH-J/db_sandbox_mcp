# db-sandbox-mcp

An MCP server for creating disposable local MariaDB sandboxes with Docker.

It is designed for AI agents that need a safe database to learn SQL, test
migrations, validate schema ideas, generate seed data, or check complex queries
during code review. Each sandbox is a temporary MariaDB container bound to
`127.0.0.1` with an isolated database and random credentials.

## Features

- Create disposable MariaDB 11 sandboxes with Docker.
- Execute single SQL statements.
- Execute multi-statement SQL scripts for migrations and seed data.
- Describe tables, columns, indexes, and foreign keys as structured JSON.
- Export schema and data as a replayable SQL dump.
- List and remove active sandboxes.
- Keep database files in container tmpfs so sandboxes are ephemeral.

## Requirements

- Python 3.10+
- Docker
- A client that can run MCP servers

## Installation

From the repository root:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
```

For development tools:

```bash
pip install -e ".[dev]"
```

## Running

Start the MCP server:

```bash
db-sandbox-mcp
```

You can also run it directly from source:

```bash
python src/server.py
```

## MCP Client Configuration

Example JSON configuration:

```json
{
  "mcpServers": {
    "db-sandbox": {
      "command": "/path/to/db-sandbox-mcp/.venv/bin/db-sandbox-mcp",
      "args": []
    }
  }
}
```

Adjust the command path for your local checkout.

## Tools

### `create_sandbox`

Create a new MariaDB sandbox.

Returns:

```json
{
  "ok": true,
  "sandbox_id": "abcd1234",
  "port": 33061
}
```

### `execute_query`

Execute one SQL statement in a sandbox.

Input:

```json
{
  "sandbox_id": "abcd1234",
  "query": "SELECT 1"
}
```

### `execute_script`

Execute a multi-statement SQL script in a sandbox. Statements are split with
`sqlparse`, then executed in order. If a statement fails, execution stops and
the response includes the failed statement index plus results from statements
that already completed.

Input:

```json
{
  "sandbox_id": "abcd1234",
  "script": "CREATE TABLE users (id INT PRIMARY KEY); INSERT INTO users VALUES (1); SELECT * FROM users;"
}
```

### `describe_schema`

Return structured schema metadata for the current sandbox database:

- tables
- columns
- indexes
- foreign keys

Input:

```json
{
  "sandbox_id": "abcd1234"
}
```

### `export_dump`

Export the current sandbox database as SQL.

Input:

```json
{
  "sandbox_id": "abcd1234",
  "include_schema": true,
  "include_data": true,
  "max_rows_per_table": 10000
}
```

### `list_sandboxes`

List sandboxes managed by the current MCP server process.

### `remove_sandbox`

Remove a sandbox and its Docker container.

Input:

```json
{
  "sandbox_id": "abcd1234"
}
```

## Example Workflow

Create a sandbox, build two tables, insert data, inspect the schema, export a
dump, and then delete the sandbox:

```sql
CREATE TABLE users (
  id INT PRIMARY KEY AUTO_INCREMENT,
  name VARCHAR(100) NOT NULL
);

CREATE TABLE orders (
  id INT PRIMARY KEY AUTO_INCREMENT,
  user_id INT NOT NULL,
  total DECIMAL(10, 2) NOT NULL,
  CONSTRAINT fk_orders_user
    FOREIGN KEY (user_id) REFERENCES users(id)
);

INSERT INTO users (name) VALUES ('Alice'), ('Bob');
INSERT INTO orders (user_id, total) VALUES (1, 19.99), (1, 42.50), (2, 7.25);

SELECT users.name, SUM(orders.total) AS revenue
FROM users
JOIN orders ON orders.user_id = users.id
GROUP BY users.id, users.name;
```

## Safety Notes

- Containers bind MariaDB only to `127.0.0.1`.
- Credentials are generated randomly for each sandbox.
- Data is stored in tmpfs at `/var/lib/mysql`.
- Containers are limited with memory, PID, and `no-new-privileges` settings.
- The server is intended for local development and agent workflows, not as a
  hosted multi-tenant database service.

## Current Limitations

- Sandboxes are tracked in process memory. If the MCP server restarts, existing
  containers may still exist in Docker, but the server cannot recover their
  random credentials.
- `execute_script` does not support custom MySQL `DELIMITER` blocks for stored
  procedures or triggers.
- `export_dump` exports all base tables; table filtering can be added later.
- Query results are capped by `max_rows`, currently 1000 rows.
- Each statement uses a MariaDB `max_statement_time`, currently 30 seconds.

## Development

Run syntax checks:

```bash
python -m compileall src
```

Run linting if development dependencies are installed:

```bash
ruff check src
```
