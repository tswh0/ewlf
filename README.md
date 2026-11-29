# ewlf.de

Minimal personal landing page with a scroll-triggered photography gallery and a password-protected `/drop` uploader. Runs as a single rootless container.

## Preview

![Landing](docs/screenshots/landing.png)
![Gallery](docs/screenshots/gallery.png)
![Lightbox](docs/screenshots/lightbox.png)

## Usage

1. Set a password for `/drop` in `.env` and start the container:
   ```bash
   echo 'DROP_PASSWORD=change-me' > .env
   mkdir -p data/photos/originals
   docker compose up -d --build
   ```
   Any photos placed in `data/photos/originals/` are processed automatically on startup (incremental 4:4:4 JPEG + ICC profile, EXIF stripped), or upload/delete directly at `https://ewlf.de/drop`.
2. Proxy to `127.0.0.1:8080` from Caddy:
   ```caddyfile
   ewlf.de {
       encode zstd gzip
       reverse_proxy 127.0.0.1:8080
   }
   ```

## Screenshot Credits

Example photos shown in the preview screenshots are via [Unsplash](https://unsplash.com/license):

- [Rodrigo Melo](https://unsplash.com/photos/eG3k60PrTGY)
- [davide ragusa](https://unsplash.com/photos/sM3lniBo2LY)
- [Rodion Kutsaev](https://unsplash.com/photos/IJ25m7fXqtk)
- [Keith Misner](https://unsplash.com/photos/v99lFTVp_ws)
- [Charles Forerunner](https://unsplash.com/photos/3fPXt37X6UQ)
- [Anthony DELANOIX](https://unsplash.com/photos/Aa8_X_YgrO4)
- [Hartmut Tobies](https://unsplash.com/photos/O9TEKuI1Icw)
- [Elisabetta Foco](https://unsplash.com/photos/dFkCXUMB4r4)
- [Pierre Bouillot](https://unsplash.com/photos/FRYtAMzphLs)

## License

[MIT](LICENSE)
