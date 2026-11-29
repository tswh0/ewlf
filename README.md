# ewlf.de

Minimal personal landing page with a scroll-triggered photography gallery. Static HTML, CSS, and vanilla JS served by Caddy.

## Preview

![Landing](docs/screenshots/landing.png)
![Gallery](docs/screenshots/gallery.png)
![Lightbox](docs/screenshots/lightbox.png)

## Usage

1. Drop source images into `photos/originals/` and generate AVIF/WebP thumbnails + `photos.json` (requires Python + Pillow):
   ```bash
   python3 build-manifest.py
   ```
2. Serve the directory with Caddy:
   ```caddyfile
   ewlf.de {
       root * /var/www/ewlf
       encode zstd gzip

       @hidden path /.* /*/.* /photos/originals/* /build-manifest.py /README.md /LICENSE /docs/* /__pycache__/*
       respond @hidden 404

       @photos path /photos/*
       header @photos Cache-Control "public, max-age=31536000, immutable"

       header {
           X-Content-Type-Options "nosniff"
           Referrer-Policy "same-origin"
           X-Frame-Options "DENY"
       }

       file_server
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
