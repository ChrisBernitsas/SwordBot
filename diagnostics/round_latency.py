"""Adjustable directional delays for two managed clients on loopback."""

import argparse
import asyncio
import json
import math

HOST = "127.0.0.1"
BACKEND = 25565
CONTROL = 25568
PORTS = {"human": 25566, "bot": 25567}
# Queue enough for one-way delay without making the proxy an unbounded byte buffer.
CHUNK, QUEUE = 16384, 64


def milliseconds(raw):
    value = float(raw)
    if not math.isfinite(value) or not 0 <= value <= 300:
        raise argparse.ArgumentTypeError("one-way delay must be 0–300 ms")
    return value / 1000


async def pipe(reader, writer, delay):
    loop = asyncio.get_running_loop()
    queue = asyncio.Queue(QUEUE)

    async def receive():
        while True:
            data = await reader.read(CHUNK)
            await queue.put((loop.time() + delay(), data))
            if not data:
                return

    async def deliver():
        while True:
            due, data = await queue.get()
            await asyncio.sleep(max(0, due - loop.time()))
            if not data:
                if writer.can_write_eof():
                    writer.write_eof()
                    await writer.drain()
                return
            writer.write(data)
            await writer.drain()

    await run_pair(receive(), deliver())


async def run_pair(first, second):
    tasks = (asyncio.create_task(first), asyncio.create_task(second))
    try:
        await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def serve(delays):
    connected = {}
    delays = dict(delays)

    async def connection(client_reader, client, role):
        server = None
        lease = object()
        if role in connected:
            client.close()
            return
        connected[role] = lease
        try:
            server_reader, server = await asyncio.wait_for(asyncio.open_connection(HOST, BACKEND), 3)
            connected[role] = server.get_extra_info("sockname")[1]
            await run_pair(pipe(client_reader, server, lambda: delays[role][0]),
                           pipe(server_reader, client, lambda: delays[role][1]))
        except (OSError, TimeoutError) as exc:
            print(f"{role} connection ended: {exc}", flush=True)
        finally:
            connected.pop(role, None)
            for stream in (server, client):
                if stream is not None:
                    stream.close()

    async def control(reader, writer):
        try:
            request = json.loads(await asyncio.wait_for(reader.readline(), .5))
            if set(request) != {"peers", "delays"} or request["peers"] != connected:
                raise ValueError("Both managed clients must be on their assigned proxy ports.")
            updates = request["delays"]
            if not isinstance(updates, dict) or not updates.keys() <= PORTS.keys():
                raise ValueError("Unknown latency role.")
            changed = {}
            for role, pair in updates.items():
                if len(pair) != 2:
                    raise ValueError("Expected two directional delays.")
                changed[role] = tuple(milliseconds(value) for value in pair)
            delays.update(changed)
            result = {"delays": {role: [1000 * x for x in pair] for role, pair in delays.items()}}
        except (ValueError, TypeError, TimeoutError, argparse.ArgumentTypeError) as error:
            result = {"error": str(error)}
        try:
            writer.write((json.dumps(result) + "\n").encode())
            await writer.drain()
        except OSError:
            pass
        finally:
            writer.close()

    human = await asyncio.start_server(lambda r, w: connection(r, w, "human"), HOST, PORTS["human"])
    async with human:
        bot = await asyncio.start_server(lambda r, w: connection(r, w, "bot"), HOST, PORTS["bot"])
        async with bot:
            admin = await asyncio.start_server(control, HOST, CONTROL, limit=1024)
            async with admin:
                for role, port in PORTS.items():
                    outgoing, incoming = delays[role]
                    print(f"{role} {HOST}:{port}: {outgoing*1000:g} ms out, {incoming*1000:g} ms in", flush=True)
                await asyncio.gather(human.serve_forever(), bot.serve_forever(), admin.serve_forever())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for role in PORTS:
        parser.add_argument(f"--{role}", nargs=2, metavar=("OUT_MS", "IN_MS"), type=milliseconds, default=(.020, .020))
    args = parser.parse_args()
    try:
        asyncio.run(serve(vars(args)))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
