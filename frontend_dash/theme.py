"""DMC theme tokens for the SDIS Metaeditor.

Configures the Mantine component defaults only; the layout chrome (dark navy
header, navy section-tab bar, calm blue/white/slate body) lives in
assets/styles.css.
"""

# Mantine theme object passed to dmc.MantineProvider.
MANTINE_THEME = {
    "primaryColor": "blue",
    # Tokens defined in assets/fonts.css (locally hosted fonts).
    "fontFamily": "var(--font-body)",
    "headings": {
        "fontFamily": "var(--font-heading)",
        "fontWeight": "400",
    },
    "defaultRadius": "sm",
    "components": {
        "TextInput": {"defaultProps": {"size": "sm"}},
        "Textarea": {"defaultProps": {"size": "sm"}},
        "Select": {"defaultProps": {"size": "sm"}},
        "Autocomplete": {"defaultProps": {"size": "sm"}},
        "Button": {"defaultProps": {"radius": "sm"}},
    },
}
