/* SPDX-License-Identifier: GPL-3.0-or-later
 * Included in cc-background-chooser.c. Keep GNOME's sources, thumbnail factory,
 * personal photo import/removal and background-chosen settings transaction. */
enum { ALL, INFINITY_OS, CLASSIC, MINIMAL, SPACE, GNOME_ART, PERSONAL, FAVORITES, RECENT, PACKS };

static char *
library_path (const char *name)
{
    return g_build_filename (g_get_user_data_dir (), "infinityos", "wallpapers", name, NULL);
}

static void
notify_user (CcBackgroundChooser *self, const char *message)
{
    adw_toast_overlay_add_toast (self->toast_overlay, adw_toast_new (message));
}

static int
position_in (char **list, const char *uri)
{
    for (int i = 0; list && list[i]; i++)
        if (g_strcmp0 (list[i], uri) == 0)
            return i;
    return -1;
}

static void
remember (CcBackgroundChooser *self, gboolean favorite, const char *uri)
{
    char ***list = favorite ? &self->favorites : &self->history;
    g_autoptr(GPtrArray) entries = g_ptr_array_new_with_free_func (g_free);
    g_autoptr(GKeyFile) state = g_key_file_new ();
    g_autofree char *dir = library_path ("");
    g_autofree char *file = library_path ("library.ini");

    if (!favorite || position_in (*list, uri) < 0)
        g_ptr_array_add (entries, g_strdup (uri));
    for (int i = 0; *list && (*list)[i] && (favorite || entries->len < 12); i++)
        if (!g_str_equal ((*list)[i], uri))
            g_ptr_array_add (entries, g_strdup ((*list)[i]));
    g_ptr_array_add (entries, NULL);
    g_strfreev (*list);
    *list = (char **) g_ptr_array_free (g_steal_pointer (&entries), FALSE);
    if (self->favorites)
        g_key_file_set_string_list (state, "Library", "favorites", (const char * const *) self->favorites,
                                    g_strv_length (self->favorites));
    if (self->history)
        g_key_file_set_string_list (state, "Library", "recent", (const char * const *) self->history,
                                    g_strv_length (self->history));
    if (g_mkdir_with_parents (dir, 0700) || !g_key_file_save_to_file (state, file, NULL))
        notify_user (self, _("Could not save your wallpaper library"));
}

static guint
collection_for (CcBackgroundChooser *self, CcBackgroundItem *item)
{
    const char *uri = cc_background_item_get_uri (item);
    const char *file = strrchr (uri, '/');
    if (g_list_store_find (self->packs, item, NULL)) return PACKS;
    if (g_list_store_find (bg_source_get_liststore (BG_SOURCE (self->recent_source)), item, NULL))
        return PERSONAL;
    if (!file || !strstr (uri, "/backgrounds/infinityos/")) return GNOME_ART;
    file++;
    if (g_str_has_prefix (file, "light-minimal-")) return MINIMAL;
    if (g_str_has_prefix (file, "space-") || g_str_equal (file, "infinityos-orbits-dark.jpg")) return SPACE;
    if (g_str_has_prefix (file, "infinityos-")) return CLASSIC;
    return INFINITY_OS;
}

static gboolean
matches_collection (gpointer data, gpointer user_data)
{
    CcBackgroundChooser *self = user_data;
    CcBackgroundItem *item = data;
    const char *uri = cc_background_item_get_uri (item);
    guint selected = gtk_drop_down_get_selected (self->collection);

    if (!uri || !*uri) return FALSE;
    /* Show the adaptive Fedora pair once, omitting its time-of-day duplicate. */
    if (g_str_has_suffix (uri, "/backgrounds/f45/default/f45.xml")) return FALSE;
    if (selected == FAVORITES) return position_in (self->favorites, uri) >= 0;
    if (selected == RECENT) return position_in (self->history, uri) >= 0;
    /* Personal files have a separate GNOME grid with delete and undo. */
    guint kind = collection_for (self, item);
    return kind != PERSONAL && (selected == ALL || kind == selected);
}

static int
recent_order (gconstpointer a, gconstpointer b, gpointer user_data)
{
    CcBackgroundChooser *self = user_data;
    if (gtk_drop_down_get_selected (self->collection) != RECENT) return 0;
    return position_in (self->history, cc_background_item_get_uri ((CcBackgroundItem *) a)) -
           position_in (self->history, cc_background_item_get_uri ((CcBackgroundItem *) b));
}

static void
update_library (CcBackgroundChooser *self)
{
    guint selected = gtk_drop_down_get_selected (self->collection);
    guint count = g_list_model_get_n_items (G_LIST_MODEL (self->library));
    guint photos = g_list_model_get_n_items (G_LIST_MODEL (bg_source_get_liststore (BG_SOURCE (self->recent_source))));
    gboolean personal = (selected == ALL || selected == PERSONAL) && photos > 0;
    gtk_widget_set_visible (self->recent_box, personal);
    gtk_widget_set_visible (GTK_WIDGET (self->flowbox), count > 0);
    gtk_widget_set_visible (self->empty, !personal && !count);
    gtk_label_set_text (GTK_LABEL (self->empty),
        selected == PERSONAL ? _("Use Add Picture to import a wallpaper.") :
        selected == FAVORITES ? _("Open a wallpaper and select the star to save it here.") :
        selected == RECENT ? _("Wallpapers you apply will appear here.") :
        selected == PACKS ? _("Choose a collection from the download menu.") : _("No wallpapers in this collection"));
}

static void
refilter (CcBackgroundChooser *self)
{
    GtkFilterListModel *filtered = GTK_FILTER_LIST_MODEL (gtk_sort_list_model_get_model (self->library));
    gtk_filter_changed (gtk_filter_list_model_get_filter (filtered), GTK_FILTER_CHANGE_DIFFERENT);
    gtk_sorter_changed (gtk_sort_list_model_get_sorter (self->library), GTK_SORTER_CHANGE_DIFFERENT);
    update_library (self);
}

static const char *
display_name (CcBackgroundItem *item)
{
    const char *name = cc_background_item_get_name (item);
    if (!name || g_str_equal (name, "Default Background")) return "Horyzont";
    const char *prefix = "Infinity OS — ";
    const char *title = strstr (name, prefix);
    return title ? title + strlen (prefix) : name;
}

typedef struct {
    CcBackgroundChooser *chooser;
    CcBackgroundItem *item;
    GtkWindow *window;
    GtkPicture *picture;
    GtkLabel *details;
} Preview;

static void
free_preview (gpointer data)
{
    Preview *preview = data;
    g_object_unref (preview->item);
    g_object_unref (preview->chooser);
    g_free (preview);
}

static void
preview_mode (GtkToggleButton *button, Preview *preview)
{
    gboolean dark = gtk_toggle_button_get_active (button);
    const char *uri = dark ? cc_background_item_get_uri_dark (preview->item) : cc_background_item_get_uri (preview->item);
    g_autoptr(GFile) file = g_file_new_for_uri (uri);
    g_autofree char *path = g_file_get_path (file);
    g_autofree char *size = NULL;
    int width, height;

    if (path && g_str_has_suffix (path, ".xml")) {
        g_autoptr(CcBackgroundPaintable) paint = cc_background_paintable_new (
            preview->chooser->thumbnail_factory, preview->item, dark ? CC_BACKGROUND_PAINT_DARK : CC_BACKGROUND_PAINT_LIGHT,
            1920, 1080, GTK_WIDGET (preview->picture));
        gtk_picture_set_paintable (preview->picture, GDK_PAINTABLE (paint));
        size = g_strdup (_("Slideshow"));
    } else {
        gtk_picture_set_file (preview->picture, file);
        if (path && g_str_has_suffix (path, ".svg"))
            size = g_strdup (_("Scalable SVG"));
        else if (path && gdk_pixbuf_get_file_info (path, &width, &height))
            size = g_strdup_printf ("%d × %d", width, height);
    }
    gtk_label_set_text (preview->details, size ? size : _("Resolution unavailable"));
}

static void
toggle_favorite (GtkToggleButton *button, Preview *preview)
{
    remember (preview->chooser, TRUE, cc_background_item_get_uri (preview->item));
    gtk_button_set_icon_name (GTK_BUTTON (button), gtk_toggle_button_get_active (button) ?
                              "starred-symbolic" : "non-starred-symbolic");
    refilter (preview->chooser);
}

static void
apply_preview (Preview *preview)
{
    CcBackgroundChooser *self = preview->chooser;
    g_autoptr(GFile) file = g_file_new_for_uri (cc_background_item_get_uri (preview->item));
    if (!g_file_query_exists (file, NULL)) {
        notify_user (self, _("This wallpaper is no longer available"));
    } else {
        remember (self, FALSE, cc_background_item_get_uri (preview->item));
        g_signal_emit (self, signals[BACKGROUND_CHOSEN], 0, preview->item);
        if (gtk_drop_down_get_selected (self->collection) == RECENT) refilter (self);
    }
    gtk_window_destroy (preview->window);
}

static gboolean
preview_key (GtkEventControllerKey *keys, guint key, guint code, GdkModifierType state, GtkWindow *window)
{
    if (key != GDK_KEY_Escape) return FALSE;
    gtk_window_destroy (window);
    return TRUE;
}

static void
open_preview (CcBackgroundChooser *self, CcBackgroundItem *item)
{
    GtkWindow *window = GTK_WINDOW (gtk_window_new ());
    GtkWidget *overlay = gtk_overlay_new ();
    GtkWidget *bar = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 8);
    GtkWidget *labels = gtk_box_new (GTK_ORIENTATION_VERTICAL, 0);
    GtkWidget *title = gtk_label_new (display_name (item));
    GtkWidget *close = gtk_button_new_from_icon_name ("window-close-symbolic");
    GtkWidget *star = gtk_toggle_button_new ();
    GtkWidget *mode = gtk_toggle_button_new_with_label (_("Dark"));
    GtkWidget *apply = gtk_button_new_with_label (_("Apply"));
    GtkEventController *keys = gtk_event_controller_key_new ();
    const char *uri = cc_background_item_get_uri (item);
    const char *night = cc_background_item_get_uri_dark (item);
    gboolean favorite = position_in (self->favorites, uri) >= 0;
    gboolean paired = night && *night && !g_str_equal (uri, night);
    Preview *preview = g_new0 (Preview, 1);
    *preview = (Preview) {g_object_ref (self), g_object_ref (item), window,
                          GTK_PICTURE (gtk_picture_new ()), GTK_LABEL (gtk_label_new (NULL))};
    g_object_set_data_full (G_OBJECT (window), "preview", preview, free_preview);
    gtk_window_set_title (window, display_name (item));
    gtk_window_set_transient_for (window, GTK_WINDOW (gtk_widget_get_root (GTK_WIDGET (self))));
    gtk_window_set_destroy_with_parent (window, TRUE);
    gtk_window_set_modal (window, TRUE);
    gtk_window_set_decorated (window, FALSE);
    gtk_window_set_child (window, overlay);
    gtk_picture_set_content_fit (preview->picture, GTK_CONTENT_FIT_COVER);
    gtk_overlay_set_child (GTK_OVERLAY (overlay), GTK_WIDGET (preview->picture));
    gtk_overlay_add_overlay (GTK_OVERLAY (overlay), bar);
    gtk_widget_set_halign (bar, GTK_ALIGN_CENTER);
    gtk_widget_set_valign (bar, GTK_ALIGN_END);
    gtk_widget_set_margin_bottom (bar, 32);
    gtk_widget_add_css_class (bar, "card");
    gtk_widget_add_css_class (bar, "toolbar");
    gtk_widget_add_css_class (title, "heading");
    gtk_label_set_ellipsize (GTK_LABEL (title), PANGO_ELLIPSIZE_END);
    gtk_label_set_max_width_chars (GTK_LABEL (title), 24);
    gtk_widget_add_css_class (GTK_WIDGET (preview->details), "caption");
    gtk_box_append (GTK_BOX (labels), title);
    gtk_box_append (GTK_BOX (labels), GTK_WIDGET (preview->details));
    gtk_button_set_icon_name (GTK_BUTTON (star), favorite ? "starred-symbolic" : "non-starred-symbolic");
    gtk_toggle_button_set_active (GTK_TOGGLE_BUTTON (star), favorite);
    gtk_widget_set_tooltip_text (star, _("Favorite"));
    gtk_widget_set_tooltip_text (close, _("Close without applying"));
    gtk_widget_set_tooltip_text (mode, _("Preview dark variant. Apply follows the system style."));
    gtk_widget_set_visible (mode, paired);
    gtk_toggle_button_set_active (GTK_TOGGLE_BUTTON (mode), paired &&
                                  adw_style_manager_get_dark (adw_style_manager_get_default ()));
    gtk_widget_add_css_class (apply, "suggested-action");
    gtk_box_append (GTK_BOX (bar), close);
    gtk_box_append (GTK_BOX (bar), labels);
    gtk_box_append (GTK_BOX (bar), star);
    gtk_box_append (GTK_BOX (bar), mode);
    gtk_box_append (GTK_BOX (bar), apply);
    g_signal_connect_swapped (close, "clicked", G_CALLBACK (gtk_window_destroy), window);
    g_signal_connect (keys, "key-pressed", G_CALLBACK (preview_key), window);
    gtk_widget_add_controller (GTK_WIDGET (window), keys);
    g_signal_connect (star, "toggled", G_CALLBACK (toggle_favorite), preview);
    g_signal_connect (mode, "toggled", G_CALLBACK (preview_mode), preview);
    g_signal_connect_swapped (apply, "clicked", G_CALLBACK (apply_preview), preview);
    preview_mode (GTK_TOGGLE_BUTTON (mode), preview);
    gtk_window_fullscreen (window);
    gtk_window_present (window);
}

/* GNOME renders timed XML backgrounds itself, even when Settings has closed.
 * Alternate between two slots so an incomplete write never changes the active pair. */
static void
rotate_collection (GtkButton *button, CcBackgroundChooser *self)
{
    static const guint durations[] = {900, 3600, 86400};
    guint seconds = durations[gtk_drop_down_get_selected (self->interval)];
    g_autoptr(GDateTime) now = g_date_time_new_now_local ();
    g_autofree char *start = g_date_time_format (now, "<background><starttime><year>%Y</year><month>%m</month>"
                                                "<day>%d</day><hour>%H</hour><minute>%M</minute>"
                                                "<second>%S</second></starttime>");
    g_autoptr(GString) light = g_string_new (start);
    g_autoptr(GString) dark = g_string_new (start);
    g_autoptr(CcBackgroundItem) rotation = NULL;
    g_autofree char *dir = library_path ("");
    g_autofree char *light_path = library_path ("rotate-a.xml");
    g_autofree char *dark_path = library_path ("rotate-a-dark.xml");
    g_autofree char *day = g_filename_to_uri (light_path, NULL, NULL);
    g_autofree char *night = NULL;
    guint count = 0;
    GtkFlowBox *boxes[] = {self->recent_flowbox, self->flowbox};

    for (guint i = 0; i < G_N_ELEMENTS (boxes); i++) {
        if (i == 0 && !gtk_widget_get_visible (self->recent_box)) continue;
        for (GtkWidget *child = gtk_widget_get_first_child (GTK_WIDGET (boxes[i])); child;
             child = gtk_widget_get_next_sibling (child)) {
            CcBackgroundItem *item = g_object_get_data (G_OBJECT (child), "item");
            if (!item || !gtk_widget_get_visible (child)) continue;
            const char *uri = cc_background_item_get_uri (item);
            const char *alt = cc_background_item_get_uri_dark (item);
            g_autofree char *path = g_filename_from_uri (uri, NULL, NULL);
            g_autofree char *other = alt && *alt ? g_filename_from_uri (alt, NULL, NULL) : NULL;
            if (!path || g_str_has_suffix (path, ".xml") || !g_file_test (path, G_FILE_TEST_IS_REGULAR)) continue;
            if (!other || g_str_has_suffix (other, ".xml") || !g_file_test (other, G_FILE_TEST_IS_REGULAR))
                g_clear_pointer (&other, g_free);
            const char *format = "<static><duration>%u</duration><file>%s</file></static>";
            g_autofree char *a = g_markup_printf_escaped (format, seconds, path);
            g_autofree char *b = g_markup_printf_escaped (format, seconds, other ? other : path);
            g_string_append (light, a);
            g_string_append (dark, b);
            count++;
        }
    }
    if (count < 2) {
        notify_user (self, _("Choose a collection with at least two available images"));
        return;
    }
    g_string_append (light, "</background>");
    g_string_append (dark, "</background>");
    if (self->active_item && g_strcmp0 (day, cc_background_item_get_uri (self->active_item)) == 0) {
        g_free (light_path);
        g_free (dark_path);
        g_free (day);
        light_path = library_path ("rotate-b.xml");
        dark_path = library_path ("rotate-b-dark.xml");
        day = g_filename_to_uri (light_path, NULL, NULL);
    }
    if (g_mkdir_with_parents (dir, 0700) ||
        !g_file_set_contents (light_path, light->str, light->len, NULL) ||
        !g_file_set_contents (dark_path, dark->str, dark->len, NULL)) {
        notify_user (self, _("Could not save your wallpaper rotation"));
        return;
    }
    night = g_filename_to_uri (dark_path, NULL, NULL);
    rotation = cc_background_item_new (day);
    g_object_set (rotation, "uri-dark", night, "name", _("Wallpaper rotation"),
                  "placement", G_DESKTOP_BACKGROUND_STYLE_ZOOM, NULL);
    g_signal_emit (self, signals[BACKGROUND_CHOSEN], 0, rotation);
    notify_user (self, _("Rotation started. Apply a single wallpaper to stop."));
}

static const char *pack_files[] = {"neptune.jpg", "umbra.jpg", "zenith.jpg", "daybreak.jpg"};
static const char *pack_names[] = {"Neptune", "Umbra", "Zenith", "Daybreak"};

static void
load_collections (CcBackgroundChooser *self)
{
    g_list_store_remove_all (self->packs);
    for (guint i = 0; i < G_N_ELEMENTS (pack_files); i++) {
        g_autofree char *path = library_path (pack_files[i]);
        if (!g_file_test (path, G_FILE_TEST_IS_REGULAR)) continue;
        g_autofree char *uri = g_filename_to_uri (path, NULL, NULL);
        g_autoptr(CcBackgroundItem) item = cc_background_item_new (uri);
        g_object_set (item, "name", pack_names[i], "placement", G_DESKTOP_BACKGROUND_STYLE_ZOOM, NULL);
        g_list_store_append (self->packs, item);
    }
}

static void
download_finished (GObject *object, GAsyncResult *result, gpointer data)
{
    g_autofree GWeakRef *weak = data;
    g_autoptr(CcBackgroundChooser) self = g_weak_ref_get (weak);
    g_weak_ref_clear (weak);
    gboolean ok = g_subprocess_wait_check_finish (G_SUBPROCESS (object), result, NULL);
    if (!self || !gtk_widget_get_root (GTK_WIDGET (self))) return;
    gtk_widget_set_sensitive (self->download, TRUE);
    if (!ok) {
        notify_user (self, _("Download failed. Check your connection and try again."));
        return;
    }
    load_collections (self);
    gtk_drop_down_set_selected (self->collection, PACKS);
    notify_user (self, _("Collection ready"));
}

static void
download_pack (GtkButton *button, CcBackgroundChooser *self)
{
    const char *id = g_object_get_data (G_OBJECT (button), "pack-id");
    g_autoptr(GSubprocess) job = g_subprocess_new (G_SUBPROCESS_FLAGS_NONE, NULL,
                                                  "/usr/libexec/infinityos-wallpaper-pack", id, NULL);
    gtk_menu_button_popdown (GTK_MENU_BUTTON (self->download));
    if (!job) {
        notify_user (self, _("Install or update infinityos-wallpapers to download collections"));
        return;
    }
    GWeakRef *weak = g_new0 (GWeakRef, 1);
    g_weak_ref_init (weak, self);
    gtk_widget_set_sensitive (self->download, FALSE);
    notify_user (self, _("Downloading and verifying wallpapers…"));
    g_subprocess_wait_check_async (job, NULL, download_finished, weak);
}

static GtkWidget *
options_menu (const char *icon, const char *title, GtkWidget *content)
{
    GtkWidget *button = gtk_menu_button_new ();
    GtkWidget *popup = gtk_popover_new ();
    gtk_menu_button_set_icon_name (GTK_MENU_BUTTON (button), icon);
    gtk_widget_set_tooltip_text (button, title);
    gtk_popover_set_child (GTK_POPOVER (popup), content);
    gtk_menu_button_set_popover (GTK_MENU_BUTTON (button), popup);
    return button;
}

static void
setup_library (CcBackgroundChooser *self)
{
    const char *names[] = {_("All wallpapers"), "Infinity", _("Classic"), _("Minimal"), _("Space"),
                           "GNOME", _("Personal"), _("Favorites"), _("Recently used"), _("Downloads"), NULL};
    const char *times[] = {_("Every 15 minutes"), _("Every hour"), _("Every day"), NULL};
    const char *packs[] = {_("Outer planets · 2.6 MB"), _("Silk · 3.2 MB")};
    GtkWidget *bar = gtk_box_new (GTK_ORIENTATION_HORIZONTAL, 8);
    GtkWidget *rotation = gtk_box_new (GTK_ORIENTATION_VERTICAL, 8);
    GtkWidget *start = gtk_button_new_with_label (_("Rotate this collection"));
    GtkWidget *downloads = gtk_box_new (GTK_ORIENTATION_VERTICAL, 6);
    g_autoptr(GKeyFile) state = g_key_file_new ();
    g_autofree char *path = library_path ("library.ini");
    GListStore *models = g_list_store_new (G_TYPE_LIST_MODEL);
    GtkFilterListModel *filtered;

    g_key_file_load_from_file (state, path, G_KEY_FILE_NONE, NULL);
    self->favorites = g_key_file_get_string_list (state, "Library", "favorites", NULL, NULL);
    self->history = g_key_file_get_string_list (state, "Library", "recent", NULL, NULL);
    self->collection = GTK_DROP_DOWN (gtk_drop_down_new_from_strings (names));
    self->interval = GTK_DROP_DOWN (gtk_drop_down_new_from_strings (times));
    gtk_drop_down_set_selected (self->interval, 1);
    gtk_accessible_update_property (GTK_ACCESSIBLE (self->collection), GTK_ACCESSIBLE_PROPERTY_LABEL, _("Collection"), -1);
    gtk_accessible_update_property (GTK_ACCESSIBLE (self->interval), GTK_ACCESSIBLE_PROPERTY_LABEL, _("Interval"), -1);
    gtk_box_append (GTK_BOX (rotation), GTK_WIDGET (self->interval));
    gtk_box_append (GTK_BOX (rotation), start);
    gtk_widget_add_css_class (start, "suggested-action");
    g_signal_connect (start, "clicked", G_CALLBACK (rotate_collection), self);
    for (guint i = 0; i < G_N_ELEMENTS (packs); i++) {
        GtkWidget *get = gtk_button_new_with_label (packs[i]);
        g_object_set_data (G_OBJECT (get), "pack-id", i == 0 ? "planets" : "silk");
        g_signal_connect (get, "clicked", G_CALLBACK (download_pack), self);
        gtk_box_append (GTK_BOX (downloads), get);
    }
    self->download = options_menu ("folder-download-symbolic", _("Download collections"), downloads);
    self->empty = gtk_label_new (NULL);
    gtk_label_set_wrap (GTK_LABEL (self->empty), TRUE);
    gtk_label_set_justify (GTK_LABEL (self->empty), GTK_JUSTIFY_CENTER);
    gtk_widget_add_css_class (self->empty, "dim-label");
    gtk_widget_set_margin_top (self->empty, 24);
    gtk_widget_set_margin_bottom (self->empty, 32);
    gtk_widget_set_margin_start (bar, 12);
    gtk_widget_set_margin_end (bar, 12);
    gtk_widget_set_margin_top (bar, 12);
    gtk_widget_set_margin_bottom (bar, 6);
    gtk_widget_set_hexpand (GTK_WIDGET (self->collection), TRUE);
    gtk_box_append (GTK_BOX (bar), GTK_WIDGET (self->collection));
    gtk_box_append (GTK_BOX (bar), options_menu ("media-playlist-repeat-symbolic", _("Rotate wallpapers"), rotation));
    gtk_box_append (GTK_BOX (bar), self->download);
    gtk_box_prepend (GTK_BOX (self), bar);
    gtk_box_append (GTK_BOX (self), self->empty);

    self->thumbnails = g_hash_table_new_full (g_direct_hash, g_direct_equal, NULL, g_object_unref);
    self->packs = g_list_store_new (CC_TYPE_BACKGROUND_ITEM);
    load_collections (self);
    g_list_store_append (models, bg_source_get_liststore (BG_SOURCE (self->wallpapers_source)));
    g_list_store_append (models, self->packs);
    g_list_store_append (models, bg_source_get_liststore (BG_SOURCE (self->recent_source)));
    filtered = gtk_filter_list_model_new (G_LIST_MODEL (gtk_flatten_list_model_new (G_LIST_MODEL (models))),
                                          GTK_FILTER (gtk_custom_filter_new (matches_collection, self, NULL)));
    self->library = gtk_sort_list_model_new (G_LIST_MODEL (filtered),
                                             GTK_SORTER (gtk_custom_sorter_new (recent_order, self, NULL)));
    g_signal_connect_object (self->library, "items-changed", G_CALLBACK (update_library), self, G_CONNECT_SWAPPED);
    g_signal_connect_object (self->collection, "notify::selected", G_CALLBACK (refilter), self, G_CONNECT_SWAPPED);
}
