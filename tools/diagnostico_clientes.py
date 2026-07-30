"""Descobre quais combinacoes de cliente e video funcionam.

Nao faz parte da aplicacao - e ferramenta de investigacao, descartavel.
"""

from pytubefix import YouTube

VIDEOS = {
    "Me at the zoo": "https://www.youtube.com/watch?v=jNQXAC9IVRw",
    "Big Buck Bunny": "https://www.youtube.com/watch?v=YE7VzlLtp-4",
    "Blender Sintel": "https://www.youtube.com/watch?v=eRsGyueVLvQ",
}

CLIENTES = [
    "WEB",
    "ANDROID",
    "IOS",
    "MWEB",
    "TV",
    "WEB_EMBED",
    "ANDROID_VR",
]

for nome, url in VIDEOS.items():
    print(f"\n{'=' * 60}\n{nome}\n{'=' * 60}")
    for cliente in CLIENTES:
        try:
            yt = YouTube(url, client=cliente)
            titulo = yt.title
            melhor = (
                yt.streams.filter(
                    adaptive=True, only_video=True, file_extension="mp4"
                )
                .order_by("resolution")
                .desc()
                .first()
            )
            audio = yt.streams.filter(only_audio=True).first()
            res = melhor.resolution if melhor else "sem video"
            aud = "ok" if audio else "SEM AUDIO"
            print(f"  {cliente:12} {res:8} audio={aud}  {titulo[:30]}")
        except Exception as exc:
            print(f"   {cliente:12} {type(exc).__name__}: {str(exc)[:50]}")
