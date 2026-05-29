import pymysql
import sqlparse


class DBExecutionError(Exception):
    pass


class DBConnect:
    def __init__(
        self,
        host="127.0.0.1",
        port=None,
        user=None,
        password=None,
        database=None,
        connect_timeout=5,
        read_timeout=30,
        write_timeout=30,
        statement_timeout_seconds=30,
        max_rows=1000,
    ):
        self.host = host
        self.port = port
        self.user = user
        self.password = password
        self.database = database
        self.connect_timeout = connect_timeout
        self.read_timeout = read_timeout
        self.write_timeout = write_timeout
        self.statement_timeout_seconds = statement_timeout_seconds
        self.max_rows = max_rows

    def connect(self):
        conn = pymysql.connect(
            host=self.host,
            user=self.user,
            password=self.password,
            database=self.database,
            port=self.port,
            connect_timeout=self.connect_timeout,
            read_timeout=self.read_timeout,
            write_timeout=self.write_timeout,
        )

        return conn

    def _set_statement_timeout(self, cursor):
        cursor.execute(
            "SET SESSION max_statement_time = %s",
            (self.statement_timeout_seconds,),
        )

    def execute(self, query):
        conn = self.connect()
        try:
            with conn.cursor() as cursor:
                self._set_statement_timeout(cursor)
                cursor.execute(query)
                if cursor.description:
                    columns = [col[0] for col in cursor.description]
                    rows = cursor.fetchmany(self.max_rows + 1)
                    truncated = len(rows) > self.max_rows
                    return columns, rows[:self.max_rows], {
                        "row_count": min(len(rows), self.max_rows),
                        "truncated": truncated,
                        "max_rows": self.max_rows,
                    }
                else:
                    conn.commit()
                    return None, None, {
                        "affected_rows": cursor.rowcount,
                    }
        except pymysql.MySQLError as e:
            raise DBExecutionError(str(e)) from e
        finally:
            conn.close()

    def execute_script(self, script: str):
        statements = [
            stmt.strip()
            for stmt in sqlparse.split(script)
            if stmt.strip()
        ]

        if not statements:
            return {
                "statement_count": 0,
                "executed_count": 0,
                "ok": True,
                "results": [],
            }

        conn = self.connect()
        results = []

        try:
            with conn.cursor() as cursor:
                self._set_statement_timeout(cursor)
                for index, stmt in enumerate(statements, start=1):
                    try:
                        cursor.execute(stmt)

                        result = {
                            "index": index,
                            "statement": self._preview_statement(stmt),
                            "ok": True,
                        }

                        if cursor.description:
                            columns = [col[0] for col in cursor.description]
                            rows = cursor.fetchmany(self.max_rows + 1)
                            truncated = len(rows) > self.max_rows

                            result.update(
                                {
                                    "columns": columns,
                                    "rows": rows[:self.max_rows],
                                    "row_count": min(len(rows), self.max_rows),
                                    "truncated": truncated,
                                    "max_rows": self.max_rows,
                                }
                            )
                        else:
                            result.update({
                                "affected_rows": cursor.rowcount,
                            })

                        results.append(result)
                    except pymysql.MySQLError as e:
                        conn.rollback()
                        return {
                            "statement_count": len(statements),
                            "executed_count": index - 1,
                            "ok": False,
                            "error_index": index,
                            "error": str(e),
                            "failed_statement": self._preview_statement(stmt),
                            "results": results,
                        }
                conn.commit()

                return {
                    "statement_count": len(statements),
                    "executed_count": len(results),
                    "ok": True,
                    "results": results,
                }
        finally:
            conn.close()

    def describe_schema(self):
        conn = self.connect()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT
                        table_name,
                        table_type,
                        engine,
                        table_rows,
                        table_comment
                    FROM information_schema.tables
                    WHERE table_schema = DATABASE()
                    ORDER BY table_name
                    """
                )
                tables = [
                    {
                        "name": row[0],
                        "type": row[1],
                        "engine": row[2],
                        "estimated_rows": row[3],
                        "comment": row[4],
                        "columns": [],
                        "indexes": [],
                        "foreign_keys": [],
                    }
                    for row in cursor.fetchall()
                ]
                tables_by_name = {table["name"]: table for table in tables}

                cursor.execute(
                    """
                    SELECT
                        table_name,
                        column_name,
                        ordinal_position,
                        column_type,
                        is_nullable,
                        column_default,
                        extra,
                        column_key,
                        column_comment
                    FROM information_schema.columns
                    WHERE table_schema = DATABASE()
                    ORDER BY table_name, ordinal_position
                    """
                )
                for row in cursor.fetchall():
                    table = tables_by_name.get(row[0])
                    if table is None:
                        continue
                    table["columns"].append(
                        {
                            "name": row[1],
                            "position": row[2],
                            "type": row[3],
                            "nullable": row[4] == "YES",
                            "default": row[5],
                            "extra": row[6],
                            "key": row[7],
                            "comment": row[8],
                        }
                    )

                cursor.execute(
                    """
                    SELECT
                        table_name,
                        index_name,
                        non_unique,
                        seq_in_index,
                        column_name,
                        index_type
                    FROM information_schema.statistics
                    WHERE table_schema = DATABASE()
                    ORDER BY table_name, index_name, seq_in_index
                    """
                )
                index_map = {}
                for row in cursor.fetchall():
                    key = (row[0], row[1])
                    if key not in index_map:
                        index_map[key] = {
                            "name": row[1],
                            "unique": row[2] == 0,
                            "type": row[5],
                            "columns": [],
                        }
                    index_map[key]["columns"].append(row[4])

                for (table_name, _), index in index_map.items():
                    table = tables_by_name.get(table_name)
                    if table is not None:
                        table["indexes"].append(index)

                cursor.execute(
                    """
                    SELECT
                        kcu.table_name,
                        kcu.constraint_name,
                        kcu.column_name,
                        kcu.referenced_table_name,
                        kcu.referenced_column_name,
                        kcu.ordinal_position,
                        rc.update_rule,
                        rc.delete_rule
                    FROM information_schema.key_column_usage AS kcu
                    LEFT JOIN information_schema.referential_constraints AS rc
                      ON rc.constraint_schema = kcu.table_schema
                     AND rc.constraint_name = kcu.constraint_name
                     AND rc.table_name = kcu.table_name
                    WHERE kcu.table_schema = DATABASE()
                      AND kcu.referenced_table_name IS NOT NULL
                    ORDER BY
                        kcu.table_name,
                        kcu.constraint_name,
                        kcu.ordinal_position
                    """
                )
                foreign_key_map = {}
                for row in cursor.fetchall():
                    key = (row[0], row[1])
                    if key not in foreign_key_map:
                        foreign_key_map[key] = {
                            "name": row[1],
                            "columns": [],
                            "referenced_table": row[3],
                            "referenced_columns": [],
                            "update_rule": row[6],
                            "delete_rule": row[7],
                        }
                    foreign_key_map[key]["columns"].append(row[2])
                    foreign_key_map[key]["referenced_columns"].append(row[4])

                for (table_name, _), foreign_key in foreign_key_map.items():
                    table = tables_by_name.get(table_name)
                    if table is not None:
                        table["foreign_keys"].append(foreign_key)

                return {
                    "database": self.database,
                    "table_count": len(tables),
                    "tables": tables,
                }
        except pymysql.MySQLError as e:
            raise DBExecutionError(str(e)) from e
        finally:
            conn.close()

    def export_dump(
        self,
        include_schema=True,
        include_data=True,
        max_rows_per_table=10000,
    ):
        if max_rows_per_table < 0:
            raise DBExecutionError(
                "max_rows_per_table must be greater than or equal to 0"
            )

        conn = self.connect()
        try:
            with conn.cursor() as cursor:
                table_names = self._get_base_table_names(cursor)
                lines = [
                    "-- db-sandbox-mcp SQL dump",
                    f"-- Database: {self.database}",
                    "",
                    "SET FOREIGN_KEY_CHECKS=0;",
                    "",
                ]
                truncated_tables = []

                for table_name in table_names:
                    quoted_table = self._quote_identifier(table_name)

                    if include_schema:
                        cursor.execute(f"SHOW CREATE TABLE {quoted_table}")
                        create_sql = cursor.fetchone()[1]
                        lines.extend(
                            [
                                f"-- Table structure for {quoted_table}",
                                f"DROP TABLE IF EXISTS {quoted_table};",
                                f"{create_sql};",
                                "",
                            ]
                        )

                    if include_data:
                        cursor.execute(
                            f"SELECT * FROM {quoted_table} LIMIT %s",
                            (max_rows_per_table + 1,),
                        )
                        rows = cursor.fetchall()
                        columns = [col[0] for col in cursor.description]
                        truncated = len(rows) > max_rows_per_table
                        rows = rows[:max_rows_per_table]

                        if rows:
                            quoted_columns = ", ".join(
                                self._quote_identifier(column) for column in columns
                            )
                            lines.append(f"-- Data for {quoted_table}")

                            for row in rows:
                                values = ", ".join(conn.escape(value) for value in row)
                                lines.append(
                                    "INSERT INTO "
                                    f"{quoted_table} ({quoted_columns}) VALUES "
                                    f"({values});"
                                )

                            lines.append("")

                        if truncated:
                            truncated_tables.append(table_name)
                            lines.extend(
                                [
                                    "-- WARNING: data truncated after "
                                    f"{max_rows_per_table} rows for {quoted_table}",
                                    "",
                                ]
                            )

                lines.extend(
                    [
                        "SET FOREIGN_KEY_CHECKS=1;",
                        "",
                    ]
                )

                return {
                    "ok": True,
                    "format": "sql",
                    "database": self.database,
                    "table_count": len(table_names),
                    "tables": table_names,
                    "include_schema": include_schema,
                    "include_data": include_data,
                    "max_rows_per_table": max_rows_per_table,
                    "truncated_tables": truncated_tables,
                    "dump": "\n".join(lines),
                }
        except pymysql.MySQLError as e:
            raise DBExecutionError(str(e)) from e
        finally:
            conn.close()

    def _get_base_table_names(self, cursor):
        cursor.execute(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = DATABASE()
              AND table_type = 'BASE TABLE'
            ORDER BY table_name
            """
        )
        return [row[0] for row in cursor.fetchall()]

    def _quote_identifier(self, identifier):
        return "`" + identifier.replace("`", "``") + "`"

    def _preview_statement(self, statement, limit=190):
        compact = " ".join(statement.split())
        if len(compact) <= limit:
            return compact
        return compact[:limit] + "..."
