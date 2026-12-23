#!/usr/bin/python3 -I
"""r2 bridge: in a container without network, local ports that lead to Unix sockets mounted from outside.

    bridge.py 8080=/bridge/relay.sock 3128=/bridge/gateway.sock -- command...

The online zone (docs/adr/0016) has no network interface: the relay and the gateway are reached through these sockets,
but Claude Code, Chrome and curl only know addresses and ports. The exit code is the command's.

Standard library only: it runs in the work images.
"""
import asyncio
import contextlib
import sys


async def copy(reader, writer):
    """One direction of a connection, until its end, which is passed on."""
    with contextlib.suppress(OSError):
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
        writer.write_eof()


def lead_to(path):
    async def connection(reader, writer):
        try:
            to_reader, to_writer = await asyncio.open_unix_connection(path)
        except OSError as e:
            print('bridge:', path, e, file=sys.stderr)
            return writer.close()
        await asyncio.gather(copy(reader, to_writer), copy(to_reader, writer))
        to_writer.close()
        writer.close()
    return connection


async def main(args):
    ports, command = args[:args.index('--')], args[args.index('--') + 1:]
    for pair in ports:
        port, path = pair.split('=')
        await asyncio.start_server(lead_to(path), '127.0.0.1', int(port))
    process = await asyncio.create_subprocess_exec(*command)
    return await process.wait()


if __name__ == '__main__':
    sys.exit(asyncio.run(main(sys.argv[1:])))
