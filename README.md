# batoolset-gui

The Qt/GUI layer of [batoolset](https://github.com/baigouy/BAtoolset): vector
shapes and images for figures (`batoolset.drawings`), figure layout
(`batoolset.figure`), LUTs with an editor and inverted LUTs (`batoolset.luts`),
painting widgets and dialogs (`batoolset.GUI`, `batoolset.dialogs`,
`batoolset.pyqts`, `batoolset.uis`) and object serialization
(`batoolset.serializations`).

It installs into the same `batoolset` package as the core library, which needs
no Qt. Since 0.2.0 these modules are no longer part of `batoolset` itself.

```bash
pip install batoolset-gui
```

This installs `batoolset` (0.2.0 or later), PyQt6 and QtPy. It is used by
[PyFigures](https://github.com/baigouy/PyFigures).

## Themes and Windows fixes for every Qt app

`batoolset.theme` gives any Qt application its look: `apply_theme(app, name)`
with `dark`, `white`, `graphite`, `warm`, `paper`, `night` or `default`,
`follow_system_theme`, and `tokens()` for widgets that match their host.
`paper` (white, one clear blue) and `night` (near-black, soft pastel accents) are
DudeMail's two looks (since 0.2.14). `theme_colours(name)` gives any theme's colours
as palette roles without applying it, for an application that draws parts itself.

On Windows, `apply_theme` also installs `batoolset.window_fixes` (since 0.2.13):

- **Screens with different scaling**: a window dragged between, say, a 150 %
  laptop and a 100 % monitor keeps the right text size and fills its window
  (Qt 6.4 sometimes kept the old screen's scale).
- **Title bars that follow the theme**: the bar Windows draws is dark on a dark
  theme and light on a light one, on every window and dialog.
- **Own taskbar icon**: `set_app_id('me.MyApp')` before the first window, and
  `install_taskbar_identity(window, app_id, name, ico_path)` to pin the icon.

An application with its own styling calls `install_window_fixes(app)` instead;
`install_titlebar_themer(app, dark=...)` takes its own light/dark rule.

## Licence

BSD 2-Clause, see [LICENSE](LICENSE).
