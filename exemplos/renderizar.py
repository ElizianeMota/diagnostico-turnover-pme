"""
Converte o relatório HTML em PDF (A4) e em imagem PNG, para o README.

Requer: pip install playwright && playwright install chromium

Uso:
    python exemplos/renderizar.py exemplos/relatorio_exemplo.html
"""
import asyncio
import sys
from pathlib import Path

from playwright.async_api import async_playwright


async def renderizar(html: Path) -> None:
    async with async_playwright() as p:
        navegador = await p.chromium.launch()
        pagina = await navegador.new_page(viewport={"width": 800, "height": 1100}, device_scale_factor=2)
        await pagina.goto(html.resolve().as_uri())
        await pagina.screenshot(path=str(html.with_suffix(".png")), full_page=True)
        await pagina.pdf(path=str(html.with_suffix(".pdf")), format="A4", print_background=True)
        await navegador.close()
    print(f"Gerados: {html.with_suffix('.png')} e {html.with_suffix('.pdf')}")


if __name__ == "__main__":
    asyncio.run(renderizar(Path(sys.argv[1])))
