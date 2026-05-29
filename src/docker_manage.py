import docker
import uuid
import socket
import time
import secrets

import docker.errors
import pymysql

class DockerManager:
    LABEL_OWNER = "db-sandbox-mcp"
    LABEL_SANDBOX_ID = "db-sandbox-mcp.sandbox_id"

    def __init__(self):
        self.client = docker.from_env()
        self.sandboxes = {}

    def _find_free_port(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    def _wait_until_ready(self, host, port, user, password, database, timeout=30):
        for _ in range(timeout):
            try:
                conn = pymysql.connect(
                    host=host,
                    port=port,
                    user=user,
                    password=password,
                    database=database,
                    connect_timeout=2,
                    read_timeout=2,
                    write_timeout=2,
                )
                conn.close()
                return True
            except pymysql.MySQLError:
                pass
            time.sleep(1)
        return False

    def create_sandbox(self, image="mariadb:11"):
        """
        Create a new sandbox environment using Docker.
        """
        sandbox_id = str(uuid.uuid4())[:8]
        name = f"sandbox_{sandbox_id}"
        port = self._find_free_port()
        database = "sandbox"
        user = "sandbox_user"
        password = secrets.token_urlsafe(24)
        root_password = secrets.token_urlsafe(24)
        try:
            container = self.client.containers.run(
                image,
                name=name,
                environment={
                    "MARIADB_ROOT_PASSWORD": root_password,
                    "MARIADB_DATABASE": database,
                    "MARIADB_USER": user,
                    "MARIADB_PASSWORD": password,
                },
                ports={"3306/tcp": ("127.0.0.1", port)},
                tmpfs={"/var/lib/mysql": ""},
                mem_limit="512m",
                pids_limit=128,
                security_opt=["no-new-privileges:true"],
                labels={
                    "app": self.LABEL_OWNER,
                    self.LABEL_SANDBOX_ID: sandbox_id,
                },
                detach=True,
            )

            # Wait until the database accepts the sandbox user's credentials.
            if not self._wait_until_ready(
                "127.0.0.1",
                port,
                user,
                password,
                database,
            ):
                container.remove(force=True)
                raise Exception("Container failed to start within the timeout period.")

            self.sandboxes[sandbox_id] = {
                "container_id": container.id,
                "name": name,
                "host": "127.0.0.1",
                "port": port,
                "user": user,
                "password": password,
                "database": database,
                "status": "running",
            }
            return sandbox_id, port
        except Exception as e:
            raise RuntimeError(f"Error creating sandbox: {e}") from e

    def remove_sandbox(self, sandbox_id):
        """
        Remove a sandbox environment.
        """
        if sandbox_id in self.sandboxes:
            container_id = self.sandboxes[sandbox_id]["container_id"]
            try:
                container = self.client.containers.get(container_id)
                container.remove(force=True)
                del self.sandboxes[sandbox_id]
                return True
            except Exception as e:
                print(f"Error removing sandbox: {e}")
                return False
        else:
            print(f"Sandbox ID {sandbox_id} not found.")
            return False

    def list_sandboxes(self):
        """
        List all active sandboxes.
        """
        result = []
        for sandbox_id, info in self.sandboxes.items():
            try:
                container = self.client.containers.get(info["container_id"])
                container.reload()
                info["status"] = container.status
            except docker.errors.NotFound:
                info["status"] = "gone"

            result.append({
                "sandbox_id": sandbox_id,
                "name": info["name"],
                "port": info["port"],
                "status": info["status"],
            })
        return result

    def get_port(self, sandbox_id):
        """
        Get the port number for a given sandbox ID.
        """
        if sandbox_id not in self.sandboxes:
            raise ValueError(f"Sandbox ID {sandbox_id} not found.")
        return self.sandboxes[sandbox_id]["port"]

    def get_database_config(self, sandbox_id):
        """
        Get database connection details for a given sandbox ID.
        """
        if sandbox_id not in self.sandboxes:
            raise ValueError(f"Sandbox ID {sandbox_id} not found.")
        info = self.sandboxes[sandbox_id]
        return {
            "host": info["host"],
            "port": info["port"],
            "user": info["user"],
            "password": info["password"],
            "database": info["database"],
        }

    def destroy_all(self):
        """
        Destroy all sandboxes.
        """
        for sandbox_id in list(self.sandboxes.keys()):
            self.remove_sandbox(sandbox_id)


if __name__ == "__main__":
    manager = DockerManager()
    sandbox_id, port = manager.create_sandbox()
    print(f"Created sandbox {sandbox_id} on port {port}")
    print("Active sandboxes:", manager.list_sandboxes())
    manager.remove_sandbox(sandbox_id)
    print(f"Removed sandbox {sandbox_id}")
    print("Active sandboxes:", manager.list_sandboxes())
