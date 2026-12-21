"""Impede que a varredura seja usada para alcançar a rede interna de quem a hospeda (SSRF)."""

from __future__ import annotations

import asyncio
import ipaddress
import socket


class DestinoProibido(Exception):
    """O endereço não pode ser visitado."""


def _publico(ip: str) -> bool:
    endereco = ipaddress.ip_address(ip.partition("%")[0])
    if isinstance(endereco, ipaddress.IPv6Address):
        embutido = endereco.ipv4_mapped or endereco.sixtofour
        if embutido:
            return embutido.is_global
        if endereco in ipaddress.ip_network("64:ff9b::/96"):
            return ipaddress.ip_address(endereco.packed[-4:]).is_global
    return endereco.is_global and not endereco.is_multicast


async def resolve(host: str, porta: int, permite_local: bool) -> str:
    """Resolve o nome uma vez e devolve o IP que deve ser usado na conexão.

    Conectar no IP já conferido evita que uma segunda consulta de DNS devolva outro endereço.
    """
    try:
        respostas = await asyncio.get_running_loop().getaddrinfo(
            host, porta, type=socket.SOCK_STREAM
        )
    except (OSError, UnicodeError) as erro:
        raise DestinoProibido(f"não achei o endereço {host}") from erro
    ips = [str(r[4][0]) for r in respostas]
    if not permite_local and not all(_publico(ip) for ip in ips):
        raise DestinoProibido("o endereço aponta para uma rede interna")
    return next((ip for ip in ips if ":" not in ip), ips[0])
