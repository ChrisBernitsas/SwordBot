"""Fixed one-way transport delays for two managed clients on the Mac loopback interface."""

import argparse
import asyncio
import math

HOST = "127.0.0.1"
BACKEND = 25565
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
            await queue.put((loop.time() + delay, data))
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
    async def connection(client_reader, client, role):
        server = None
        try:
            server_reader, server = await asyncio.wait_for(asyncio.open_connection(HOST, BACKEND), 3)
            outbound, inbound = delays[role]
            await run_pair(pipe(client_reader, server, outbound), pipe(server_reader, client, inbound))
        except (OSError, TimeoutError) as exc:
            print(f"{role} connection ended: {exc}", flush=True)
        finally:
            for stream in (server, client):
                if stream is not None:
                    stream.close()

    # Two endpoints only. Roll back the first bind if the second port is occupied.
    human = await asyncio.start_server(lambda r, w: connection(r, w, "human"), HOST, PORTS["human"])
    async with human:
        bot = await asyncio.start_server(lambda r, w: connection(r, w, "bot"), HOST, PORTS["bot"])
        async with bot:
            for role, port in PORTS.items():
                outgoing, incoming = delays[role]
                print(f"{role} {HOST}:{port}: {outgoing*1000:g} ms out, {incoming*1000:g} ms in", flush=True)
            await asyncio.gather(human.serve_forever(), bot.serve_forever())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for role in PORTS:
        parser.add_argument(f"--{role}", nargs=2, metavar=("OUT_MS", "IN_MS"), type=milliseconds, required=True)
    args = parser.parse_args()
    try:
        asyncio.run(serve(vars(args)))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
