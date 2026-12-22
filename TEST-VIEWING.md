# Preview the venue display

From the repository root, run the following command.

```sh
python -m http.server 8000 --bind 127.0.0.1 --directory public
```

Open [the preview](http://127.0.0.1:8000/test-output.html?delay=5000). You should see **Wired**, followed by **10CCLO** after five seconds. [Include classes and switch to midnight](http://127.0.0.1:8000/test-output.html?delay=5000&includeClasses=true&theme=midnight) to check the third sample slide. The theme is saved for this browser origin.

The preview uses the live layout and JavaScript with a dedicated sample mode. It never requests event feeds. Keep its markup aligned with [fullscreen.html](public/fullscreen.html). Opening the file directly can prevent module imports.

For a separate data check, open the [static display](http://127.0.0.1:8000/fullscreen.html) and compare the titles with [events.json](http://127.0.0.1:8000/events.json). For videos, follow the [Python setup](README.md#run-the-display). Stop the preview server with Ctrl+C.
