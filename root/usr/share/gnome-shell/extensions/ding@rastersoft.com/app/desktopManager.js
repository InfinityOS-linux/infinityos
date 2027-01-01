/* DING: Desktop Icons New Generation for GNOME Shell
 *
 * Copyright (C) 2019-2025 Sergio Costas (rastersoft@gmail.com)
 * Based on code original (C) Carlos Soriano
 * Some code from Gtk4 DING version by (C) Sundeep Mediratta (smedius@gmail.com)
 *
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation, version 3 of the License.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program.  If not, see <http://www.gnu.org/licenses/>.
 */
// SPDX-License-Identifier: GPL-3.0-only
'use strict';
import GLib from 'gi://GLib';
import GLibUnix from 'gi://GLibUnix';
import Gtk from 'gi://Gtk?version=4.0';
import Gdk from 'gi://Gdk?version=4.0';
import Gio from 'gi://Gio';
import GObject from 'gi://GObject';
import Adw from 'gi://Adw?version=1';

import * as dndClipboardUtils from './dndClipboardUtils.js';
import {registerDockFileTarget} from './binDrop.js';
import {registerDockFileSource} from './dockFileSource.js';
import * as FileItem from './fileItem.js';
import * as stackItem from './stackItem.js';
import * as DesktopGrid from './desktopGrid.js';
import * as DesktopIconsUtil from './desktopIconsUtil.js';
import * as Prefs from './preferences.js';
import * as Enums from './enums.js';
import * as NotifyX11UnderWayland from './notifyX11UnderWayland.js';
import * as DBusUtils from './dbusUtils.js';
import * as AskRenamePopup from './askRenamePopup.js';
import * as ShowErrorPopup from './showErrorPopup.js';
import * as Thumbnails from './thumbnails.js';
import * as FileItemMenu from './fileItemMenu.js';
import * as AutoAr from './autoAr.js';
import * as SignalManager from './signalManager.js';
import * as DesktopMenu from './desktopMenu.js';
import * as MonitorLayouts from './monitorLayouts.js';

const Gettext = imports.gettext.domain('ding');

const _ = Gettext.gettext;

export var DesktopManager = class {
    constructor(mainApp, dbusManager, desktopList, codePath, asDesktop, primaryIndex) {
        this.mainApp = mainApp;
        if (asDesktop) {
            registerDockFileSource(mainApp);
            registerDockFileTarget(mainApp);
        }
        this.dbusManager = dbusManager;
        this._lastSelected = null;
        this._fileList = [];
        this._entrancePending = asDesktop;
        this._desktopMenu = new DesktopMenu.DesktopMenu(this, mainApp, dbusManager);
        this.using_X11 = Gdk.Display.get_default().constructor.$gtype.name === 'GdkX11Display';
        if (asDesktop) {
            this.mainApp.hold(); // Don't close the application if there are no desktops
            this._hold_active = true;
            if (this.using_X11) {
                // the system is using Wayland, but GTK is using X11!!!!!!
                DBusUtils.extensionControl.activate_action('disableTimer', null);
                if (Prefs.desktopSettings.get_boolean('check-x11wayland')) {
                    this._notifyX11UnderWayland = new NotifyX11UnderWayland.NotifyX11UnderWayland(doNotShowAnymore => {
                        this._notifyX11UnderWayland = null;
                        if (doNotShowAnymore)
                            Prefs.desktopSettings.set_boolean('check-x11wayland', false);
                    });
                }
            } else {
                // if the problem is fixed and appears again, DING should show the message
                Prefs.desktopSettings.set_boolean('check-x11wayland', true);
            }
        }
        this._clickCaptured = false;
        this._popupCounter = 0;

        this.dbusManager = dbusManager;
        this._cssColorProviderSelection = null;
        this._adwStyleManager = Adw.StyleManager.get_default();
        this._adwStyleManager.connect('notify::accent-color-rgba',
            () => this._configureSelectionColor());

        this.autoAr = new AutoAr.AutoAr(this);

        this._primaryIndex = primaryIndex;
        if (primaryIndex < desktopList.length)
            this._primaryScreen = desktopList[primaryIndex];
        else
            this._primaryScreen = null;

        this._clickX = 0;
        this._clickY = 0;
        this._dragList = null;
        this.dragItem = null;
        this._activeDrag = null;
        this._dragItems = null;
        this.thumbnailLoader = new Thumbnails.ThumbnailLoader(this, codePath);
        this._codePath = codePath;
        this._asDesktop = asDesktop;
        this._desktopList = desktopList;
        this._iconLayoutKey = MonitorLayouts.layoutKey(desktopList);
        this._desktops = [];
        this._desktopFilesChanged = false;
        this._readingDesktopFiles = false;
        this._desktopDir = DesktopIconsUtil.getDesktopDir();
        this.desktopFsId = this._desktopDir.query_info('id::filesystem', Gio.FileQueryInfoFlags.NONE, null).get_attribute_string('id::filesystem');
        this._updateWritableByOthers();
        this._monitorDesktopDir = this._desktopDir.monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, null);
        this._monitorDesktopDir.set_rate_limit(100);
        this._monitorDesktopDir.connect('changed', (obj, file, otherFile, eventType) => this._updateDesktopIfChanged(file, otherFile, eventType));

        this._fileItemMenu = new FileItemMenu.FileItemMenu(this, mainApp);
        this._showHidden = Prefs.gtkSettings.get_boolean('show-hidden');
        this.showDropPlace = Prefs.desktopSettings.get_boolean('show-drop-place');
        this.showLinkEmblem = Prefs.desktopSettings.get_boolean('show-link-emblem');
        this._interfaceSettings = new Gio.Settings({schema_id: 'org.gnome.desktop.interface'});
        this._updateLabelTextColor = () => {
            const darkText = this._interfaceSettings.get_string('color-scheme') !== 'prefer-dark' ||
                Prefs.desktopSettings.get_boolean('dark-text-in-labels');
            if (this.darkText === darkText)
                return;
            this.darkText = darkText;
            for (const item of this._fileList)
                item.setLabelTextColor(darkText);
        };
        this.darkText = this._interfaceSettings.get_string('color-scheme') !== 'prefer-dark' ||
            Prefs.desktopSettings.get_boolean('dark-text-in-labels');
        this._interfaceSettings.connect('changed::color-scheme', this._updateLabelTextColor);
        this._settingsId = Prefs.desktopSettings.connect('changed', (obj, key) => {
            if (key === 'dark-text-in-labels') {
                this._updateLabelTextColor();
                return;
            }
            if (key === 'show-link-emblem') {
                this.showLinkEmblem = Prefs.desktopSettings.get_boolean('show-link-emblem');
                this._updateDesktop().catch(e => {
                    print(`Exception while updating Desktop after Show Emblems changed: ${e.message}\n${e.stack}`);
                });
                return;
            }
            if (key === 'icon-size') {
                this._fileList.forEach(x => x.removeFromGrid(false));
                for (const desktop of this._desktops)
                    desktop.resizeGrid();

                this._fileList.forEach(x => x.updateIcon());
                this._placeAllFilesOnGrids(true);
                this._updateDesktop().catch(e => {
                    print(`Exception while updating Desktop after Show Emblems changed: ${e.message}\n${e.stack}`);
                });
                return;
            }
            if (key === Enums.SortOrder.ORDER) {
                if (this.keepStacked)
                    this.doStacks(true);
                else
                    this.doSorts(true);

                return;
            }
            if (key === 'unstackedtypes') {
                if (this.keepStacked)
                    this.doStacks(true);

                return;
            }
            if (key === 'keep-stacked') {
                this.keepStacked = Prefs.desktopSettings.get_boolean('keep-stacked');
                if (!this.keepStacked)
                    this._unstack();
                else
                    this.doStacks(true);

                return;
            }
            if (key === 'keep-arranged') {
                this.keepArranged = Prefs.desktopSettings.get_boolean('keep-arranged');
                if (this.keepArranged)
                    this.doSorts(true);

                return;
            }
            this.showDropPlace = Prefs.desktopSettings.get_boolean('show-drop-place');
            this._updateDesktop().catch(e => {
                print(`Exception while updating Desktop after Settings Changed: ${e.message}\n${e.stack}`);
            });
        });
        Prefs.gtkSettings.connect('changed', (obj, key) => {
            if (key === 'show-hidden') {
                this._showHidden = Prefs.gtkSettings.get_boolean('show-hidden');
                this._updateDesktop().catch(e => {
                    print(`Exception while updating Desktop after Hidden Settings Changed: ${e.message}\n${e.stack}`);
                });
            }
        });
        Prefs.nautilusSettings.connect('changed', (obj, key) => {
            if (key === 'show-image-thumbnails') {
                this._updateDesktop().catch(e => {
                    print(`Exception while updating Desktop after Nautilus Settings Changed: ${e.message}\n${e.stack}`);
                });
            }
        });
        this._gtkIconTheme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default());
        this._gtkIconTheme.connect('changed', () => {
            this._updateDesktop().catch(e => {
                print(`Exception while updating Desktop after Gtk Icon Theme Change: ${e.message}\n${e.stack}`);
            });
        });
        this._volumeMonitor = Gio.VolumeMonitor.get();
        this._volumeMonitor.connect('mount-added', () => {
            this._updateDesktop().catch(e => {
                print(`Exception while updating Desktop after mount added: ${e.message}\n${e.stack}`);
            });
        });
        this._volumeMonitor.connect('mount-removed', () => {
            this._updateDesktop().catch(e => {
                print(`Exception while updating Desktop after mount removed: ${e.message}\n${e.stack}`);
            });
        });

        this.rubberBand = false;

        let cssProvider = new Gtk.CssProvider();
        const gtkSettings = Gtk.Settings.get_default();
        gtkSettings.bind_property('gtk-interface-color-scheme', cssProvider, 'prefers-color-scheme', GObject.BindingFlags.SYNC_CREATE);
        gtkSettings.bind_property('gtk-interface-contrast', cssProvider, 'prefers-contrast', GObject.BindingFlags.SYNC_CREATE);
        cssProvider.load_from_file(Gio.File.new_for_path(GLib.build_filenamev([codePath, 'stylesheet.css'])));
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), cssProvider, Gtk.STYLE_PROVIDER_PRIORITY_USER);
        cssProvider = undefined;
        this._configureSelectionColor();
        this._createGridWindows();

        DBusUtils.GtkVfsMetadata.connectSignalToProxy('AttributeChanged', this._metadataChanged.bind(this));
        this._allFileList = null;
        this._forcedExit = false;
        this._updateDesktop().catch(e => {
            print(`Exception while Initiating Desktop: ${e.message}\n${e.stack}`);
        });

        this._scriptsList = [];

        this.ignoreKeys = [Gdk.KEY_space, Gdk.KEY_Shift_L, Gdk.KEY_Shift_R, Gdk.KEY_Control_L, Gdk.KEY_Control_R, Gdk.KEY_Caps_Lock, Gdk.KEY_Shift_Lock, Gdk.KEY_Meta_L, Gdk.KEY_Meta_R, Gdk.KEY_Alt_L, Gdk.KEY_Alt_R, Gdk.KEY_Super_L, Gdk.KEY_Super_R, Gdk.KEY_ISO_Level3_Shift, Gdk.KEY_ISO_Level5_Shift];


        // Check if Nautilus is available
        if (!GLib.find_program_in_path('nautilus')) {
            this._errorWindow = new ShowErrorPopup.ShowErrorPopup(_('Nautilus File Manager not found'),
                _('The Nautilus File Manager is mandatory to work with Desktop Icons NG.'),
                true);
        }
        this._pendingDropFiles = {};
        if (this._asDesktop) {
            const signalAdd = GLibUnix.signal_add ?? GLibUnix.signal_add_full;
            this._sigtermID = signalAdd(GLib.PRIORITY_DEFAULT, 15, () => {
                GLib.source_remove(this._sigtermID);
                this._desktopMenu.hideDesktopMenu();
                for (const desktop of this._desktops)
                    desktop.destroy();

                this._desktops = [];
                this._forcedExit = true;
                if (this._desktopEnumerateCancellable)
                    this._desktopEnumerateCancellable.cancel();

                if (this._hold_active) {
                    this.mainApp.release();
                    this._hold_active = false;
                }
                return false;
            });
        }
        if (this._asDesktop)
            this._dbusAdvertiseUpdate();
    }

    _metadataChanged(proxy, nameOwner, args) {
        const filepath = GLib.build_filenamev([GLib.get_home_dir(), args[1]]);
        if (this._desktopDir.get_path() === GLib.path_get_dirname(filepath)) {
            for (const fileItem of this.updateFileList()) {
                if (fileItem.path === filepath) {
                    fileItem.updatedMetadata();
                    break;
                }
            }
        }
    }

    updateFileList() {
        let updateFileList;
        if (this._allFileList && (this._allFileList.length > 0))
            updateFileList = this._allFileList;
        else
            updateFileList = this._fileList;

        return updateFileList;
    }

    _dbusAdvertiseUpdate() {
        DBusUtils.extensionControl.connect('action-state-changed', (actionGroup, actionName, data) => {
            if (actionName === 'desktopGeometry')
                this.updateGridWindows(data.recursiveUnpack());
        });
        DBusUtils.extensionControl.connect('action-added', (actionGroup, actionName) => {
            // this signal allows us to know when the action is available and we can read the initial value
            if (actionName === 'desktopGeometry') {
                const data = DBusUtils.extensionControl.get_action_state('desktopGeometry');
                this.updateGridWindows(data.recursiveUnpack());
            }
        });
        // This is required to trigger the 'action-added' signal
        DBusUtils.extensionControl.list_actions();
    }

    updateGridWindows(newdesktoplist) {
        if ((newdesktoplist.length > 0) && ('primaryMonitor' in newdesktoplist[0])) {
            this._primaryIndex = newdesktoplist[0].primaryMonitor;
            this._primaryScreen = newdesktoplist[this._primaryIndex] ?? null;
            console.log(`Primary screen is ${this._primaryIndex}`);
        }
        if (newdesktoplist.length === this._desktopList.length) {
            const gridschanged = [];
            for (let index = 0; index < newdesktoplist.length; index++) {
                const area = newdesktoplist[index];
                const area2 = this._desktopList[index];
                if ((area.x !== area2.x) ||
                    (area.y !== area2.y) ||
                    (area.width !== area2.width) ||
                    (area.height !== area2.height) ||
                    (area.scaleFactor !== area2.scaleFactor) ||
                    (area.monitorIndex !== area2.monitorIndex)) {
                    gridschanged.push(index);
                    continue;
                }
                if ((area.marginTop !== area2.marginTop) ||
                    (area.marginBottom !== area2.marginBottom) ||
                    (area.marginLeft !== area2.marginLeft) ||
                    (area.marginRight !== area2.marginRight)) {
                    if (!gridschanged.includes(index))
                        gridschanged.push(index);
                }
            }
            if (gridschanged.length === 0)
                return;
        }
        this._desktopList = newdesktoplist;
        this._iconLayoutKey = MonitorLayouts.layoutKey(newdesktoplist);
        if (this._primaryIndex < this._desktopList.length)
            this._primaryScreen = this._desktopList[this._primaryIndex];
        else
            this._primaryScreen = null;

        this._createGridWindows();
        this._updateDesktop().catch(e => {
            console.log(`Exception while updating Desktop after Show Emblems changed: ${e.message}\n${e.stack}`);
        });
    }

    getPrimaryMonitor() {
        return this._desktopMain;
    }

    _createGridWindows() {
        this._desktopMenu.hideDesktopMenu();
        this._removeAllFilesFromGrids();
        for (const desktop of this._desktops)
            desktop.destroy();

        this._desktops = [];
        this._desktopMain = null;
        if (this._desktopList.length !== 0) {
            const primaryMonitor = this._desktopList[0].primaryMonitor;
            this._desktopMain = this._desktopList[primaryMonitor];
        }
        for (const desktopIndex in this._desktopList) {
            console.log(`Creating desktop index ${desktopIndex}`);
            const desktop = this._desktopList[desktopIndex];
            let desktopName;
            if (this._asDesktop) {
                // this name must match the one used in emulateX11WindowType
                desktopName = `Desktop Icons ${desktop.monitorIndex + 1}`;
            } else {
                desktopName = `DING ${desktop.monitorIndex + 1}`;
            }
            this._desktops.push(new DesktopGrid.DesktopGrid(this, desktopName, desktop, this._asDesktop));
        }
    }

    _configureSelectionColor() {
        if (this._cssColorProviderSelection !== null) {
            Gtk.StyleContext.remove_provider_for_display(
                Gdk.Display.get_default(),
                this._cssColorProviderSelection
            );
        }

        this.selectColor = this._adwStyleManager.get_accent_color_rgba();
        const cssColorDefinition =
            `@define-color desktop_icons_bg_color ${this.selectColor.to_string()};\n`;
        this._cssColorProviderSelection = new Gtk.CssProvider();
        // fix for api change Gtk 4.9
        try {
            this._cssColorProviderSelection.load_from_data(cssColorDefinition);
        } catch {
            const gsizeLength = -1; // NULL terminated string
            this._cssColorProviderSelection.load_from_data(
                cssColorDefinition,
                gsizeLength
            );
        }
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            this._cssColorProviderSelection,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        );
    }

    _clearCoordinatesAttribute(info) {
        info.set_attribute_string('metadata::nautilus-icon-position', '');
        info.set_attribute_string('metadata::nautilus-icon-position2', '');
    }

    clearFileCoordinates(fileList, dropCoordinates) {
        for (const element of fileList) {
            const file = Gio.File.new_for_uri(element);
            if (!file.is_native() || !file.query_exists(null)) {
                if (dropCoordinates !== null)
                    this._pendingDropFiles[file.get_basename()] = dropCoordinates;

                continue;
            }
            const info = new Gio.FileInfo();
            this._clearCoordinatesAttribute(info);
            info.set_attribute_string(MonitorLayouts.ATTRIBUTE, '');
            info.set_attribute_string(MonitorLayouts.LEGACY_POSITION_ATTRIBUTE, '');
            if (dropCoordinates !== null)
                info.set_attribute_string('metadata::nautilus-drop-position', `${dropCoordinates[0]},${dropCoordinates[1]}`);

            try {
                file.set_attributes_from_info(info, Gio.FileQueryInfoFlags.NONE, null);
            } catch {}
        }
    }

    doMoveWithDragAndDrop(xOrigin, yOrigin, xDestination, yDestination) {
        const keepArranged = this.keepArranged || this.keepStacked;
        if (this.sortSpecialFolders && keepArranged)
            return;

        // Find the grid where the destination lies and aim towards the positive side, middle of grid to ensure drop in the grid
        for (const desktop of this._desktops) {
            const grid = desktop.getGridAt(xDestination, yDestination, true);
            if (grid !== null) {
                xDestination = grid[0] + desktop._elementWidth / 2;
                yDestination = grid[1] + desktop._elementHeight / 2;
                break;
            }
        }
        const deltaX = xDestination - xOrigin;
        const deltaY = yDestination - yOrigin;
        const fileItems = [];
        for (const item of this._dragItems) {
            if (keepArranged && !item.isSpecial)
                continue;
            const [x, y] = item.getCoordinates();
            fileItems.push(item);
            item.removeFromGrid(false);
            item.savedCoordinates = [x + deltaX, y + deltaY];
        }
        // force to store the new coordinates
        this._addFilesToDesktop(fileItems, Enums.StoredCoordinates.OVERWRITE);
        if (this.keepArranged) {
            this._updateDesktop().catch(e => {
                print(`Exception while doing move with drag and drop and keeping arranged: ${e.message}\n${e.stack}`);
            });
        }
    }

    clearKeyboardFocus() {
        for (const item of this._fileList) {
            if (item.isKeyboardSelected)
                item.isKeyboardSelected = false;
        }
    }

    prepareDrag(source) {
        if (!this._fileList.includes(source))
            return null;
        if (!source.isSelected)
            this.selected(source, Enums.Selection.ALONE);
        // Only explicit selections travel with the grabbed item. Keyboard
        // focus alone is not consent to move another file.
        return [source, ...this._fileList.filter(item => item !== source && item.isSelected)];
    }

    onDragBegin(item, drag, selection) {
        this._dragList = null;
        this._activeDrag = drag;
        this._dragItems = selection;
        this.dragItem = item;
    }

    isCurrentDrag(drag) {
        return Boolean(drag && drag === this._activeDrag);
    }

    canDropOnItem(drag, target) {
        return this.isCurrentDrag(drag) &&
            !this._dragItems.some(item => item === target || item.isSpecial);
    }

    onDragMotion(x, y) {
        if (this.dragItem === null) {
            for (const desktop of this._desktops)
                desktop.refreshDrag([[0, 0]], x, y);

            return;
        }
        if (this._dragList === null) {
            const itemList = this._dragItems;
            if (!itemList)
                return;

            let [x1, y1] = this.dragItem.getCoordinates();
            const oX = x1;
            const oY = y1;
            this._dragList = [];
            for (const item of itemList) {
                [x1, y1] = item.getCoordinates();
                this._dragList.push([x1 - oX, y1 - oY]);
            }
        }
        for (const desktop of this._desktops)
            desktop.refreshDrag(this._dragList, x, y);
    }

    onDragLeave() {
        this._dragList = null;
        for (const desktop of this._desktops)
            desktop.refreshDrag(null, 0, 0);
    }

    onDragEnd(drag) {
        if (drag && drag !== this._activeDrag)
            return;
        this.onDragLeave();
        this._activeDrag = null;
        this._dragItems = null;
        this.dragItem = null;
        this._clickCaptured = false;
    }

    onDragDataReceived(dropInfo, xDestination, yDestination) {
        this.onDragLeave();
        switch (dropInfo.mimetype) {
        case Enums.DndTargetInfo.GNOME_ICON_LIST:
        case Enums.DndTargetInfo.URI_LIST:
            {
                if (dropInfo.filelist.length === 0)
                    return;
                this.clearFileCoordinates(dropInfo.filelist, [xDestination, yDestination]);
                let move = false;
                if (!dropInfo.hasWebUri) {
                    const data = Gio.File.new_for_uri(dropInfo.filelist[0]).query_info('id::filesystem', Gio.FileQueryInfoFlags.NONE, null);
                    move = dropInfo.action === Gdk.DragAction.MOVE ||
                        this.desktopFsId === data.get_attribute_string('id::filesystem');
                }
                if (move)
                    DBusUtils.RemoteFileOperations.MoveURIsRemote(dropInfo.filelist, this._desktopDir.get_uri());
                else
                    DBusUtils.RemoteFileOperations.CopyURIsRemote(dropInfo.filelist, this._desktopDir.get_uri());
            }
            break;
        case Enums.DndTargetInfo.TEXT_PLAIN:
        case Enums.DndTargetInfo.TEXT_PLAIN_UTF8:
            {
                const dropCoordinates = [xDestination, yDestination];
                this.detectURLorText(dropInfo.data, dropCoordinates);
            }
            break;
        }
    }

    async saveBrowserDrop(drop, format, coordinates) {
        const types = Enums.DndTargetInfo;
        if (format === types.PNG) {
            let stem = _('Dropped Image');
            if (drop.get_formats().contain_mime_type(types.MOZ_FILENAME)) {
                const name = await dndClipboardUtils.readDropText(drop, types.MOZ_FILENAME, 'utf-16le');
                // Firefox also advertises PNG pixels for other image types.
                // Preserve the original file when it offers a different extension.
                if (/\.[a-z0-9]{1,8}$/i.test(name) && !/\.png$/i.test(name) &&
                    drop.get_formats().contain_mime_type(types.URI_LIST)) {
                    const list = await dndClipboardUtils.readDropText(drop, types.URI_LIST);
                    const files = GLib.Uri.list_extract_uris(list);
                    if (files.length && files.every(uri => /^(https?|file):/i.test(uri))) {
                        this.clearFileCoordinates(files, coordinates);
                        DBusUtils.RemoteFileOperations.CopyURIsRemote(files, this._desktopDir.get_uri());
                        return;
                    }
                }
                stem = name.replace(/\.[^.]*$/, '') || stem;
            }
            const [stream] = await drop.read_async_promise([format], GLib.PRIORITY_DEFAULT, null);
            await DesktopIconsUtil.saveDroppedFile(this._desktopDir, stream, stem, '.png', coordinates);
            return;
        }
        const encoding = format === types.MOZ_URL ? 'utf-16le' : 'utf-8';
        const text = await dndClipboardUtils.readDropText(drop, format, encoding);
        const [link, title] = text.split(/\r?\n/);
        await this.writeURLlinktoDesktop(link, coordinates, title);
    }

    detectURLorText(text, coordinates) {
        if (/^(https?|ftp|rtsp|mms):\/\//i.test(text.trim())) {
            this.writeURLlinktoDesktop(text.trim(), coordinates).catch(console.error);
        } else {
            const filename = `Dragged Text-${GLib.uuid_string_random()}.txt`;
            DesktopIconsUtil.writeTextFileToDesktop(text, filename, coordinates);
        }
    }

    async writeURLlinktoDesktop(link, coordinates, title) {
        if (!link || /[\x00-\x20\x7f]/.test(link) || !/^(https?|ftp|rtsp|mms):\/\//i.test(link))
            throw new Error('Invalid dropped URL');
        const host = GLib.Uri.parse(link, GLib.UriFlags.NONE).get_host();
        if (!host)
            throw new Error('Dropped URL has no host');
        const escaped = GLib.markup_escape_text(link, -1);
        const html = `<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0; url=${escaped}"><a href="${escaped}">${escaped}</a>\n`;
        const stream = Gio.MemoryInputStream.new_from_bytes(new GLib.Bytes(new TextEncoder().encode(html)));
        await DesktopIconsUtil.saveDroppedFile(this._desktopDir, stream, title || host, '.html', coordinates);
    }

    clickCaptured() {
        this._desktopMenu.hideDesktopMenu();
        this._clickCaptured = true;
    }

    onPressMainButton(controller, x, y) {
        this._desktopMenu.hideDesktopMenu();
        if (this._clickCaptured)
            return;

        this._pressedMouseButton(x, y);
        const state = DesktopIconsUtil.getControllerStatus(controller);
        if (!state.shift && !state.control) {
            // clear selection
            this.unselectAll();
        }
        this._startRubberband(x, y);
    }

    onReleaseMainButton() {
        this._clickCaptured = false;
        if (this.rubberBand) {
            this.rubberBand = false;
            this.selectionRectangle = null;
        }
        for (const grid of this._desktops)
            grid.queue_draw();

        return false;
    }

    _pressedMouseButton(x, y) {
        this._desktopMenu.setClickCoordinates(x, y);
        this._clickX = Math.floor(x);
        this._clickY = Math.floor(y);
    }

    onPressRightButton(controller, x, y, container, grid) {
        const [x2, y2] = grid.coordinatesLocalToGlobal(x, y);
        this._pressedMouseButton(x2, y2);
        this._desktopMenu.showDesktopMenu(x, y, container);
    }

    onPressMiddleButton() {
        DBusUtils.extensionControl.activate_action('toggleOverview', null);
    }

    showPopup() {
        this._popupCounter++;
    }

    hidePopup() {
        if (this._popupCounter > 0)
            this._popupCounter--;
        else
            console.log('Mismatched hidePopup() and showPopup() calls');
    }

    _getTopLeftIcon() {
        if (this._fileList.length === 0)
            return null;

        let currentCoords = null;
        let currentItem = null;
        for (const item of this._fileList) {
            const newCoords = item.getCoordinates();
            if ((currentCoords === null) || (newCoords[0] < currentCoords[0]) || (newCoords[1] < currentCoords[1])) {
                currentCoords = newCoords;
                currentItem = item;
            }
        }
        return currentItem;
    }

    _getBottomRightIcon() {
        if (this._fileList.length === 0)
            return null;

        let currentCoords = null;
        let currentItem = null;
        for (const item of this._fileList) {
            const newCoords = item.getCoordinates();
            if ((currentCoords === null) || (newCoords[0] > currentCoords[0]) || (newCoords[1] > currentCoords[1])) {
                currentCoords = newCoords;
                currentItem = item;
            }
        }
        return currentItem;
    }

    _setIconAsSelected(icon) {
        this._fileList.forEach(fileItem => {
            fileItem.isKeyboardSelected = fileItem === icon;
        });
    }

    _getLastKeyboardIcon() {
        if ((this._lastSelected !== null) && this._fileList.includes(this._lastSelected)) {
            this._setIconAsSelected(this._lastSelected);
            return this._lastSelected;
        }
        return null;
    }

    _getCurrentKeyboardIcon() {
        let currentKeyboardIcon = null;

        for (const fileItem of this._fileList) {
            if ((currentKeyboardIcon === null) && fileItem.isKeyboardSelected)
                currentKeyboardIcon = fileItem;
            else if (fileItem.isKeyboardSelected)
                fileItem.isKeyboardSelected = false;
        }
        return currentKeyboardIcon;
    }

    onKeyRelease(keyval, keycode, state) {
        if (this._popupCounter !== 0)
            return false;

        const isCtrl = (state & Gdk.ModifierType.CONTROL_MASK) !== 0;
        const isShift = (state & Gdk.ModifierType.SHIFT_MASK) !== 0;

        if ((keyval === Gdk.KEY_Left) || (keyval === Gdk.KEY_Right) ||
        (keyval === Gdk.KEY_Up) || (keyval === Gdk.KEY_Down)) {
            let selected = this._getCurrentKeyboardIcon();
            if (!selected) {
                selected = this._getLastKeyboardIcon();
                if (selected)
                    return false;
            }
            // if there is no last selected, or the last selected isn't in the desktop
            // (for example, because it was deleted), select the top-left icon.
            if (!selected) {
                selected = this._getTopLeftIcon();
                if (selected)
                    selected.isKeyboardSelected = true;

                this._lastSelected = selected;
                return false;
            }
            const selectedCoordinates = selected.getCoordinates();
            let index;
            let multiplier;
            switch (keyval) {
            case Gdk.KEY_Left:
                index = 0;
                multiplier = -1;
                break;
            case Gdk.KEY_Right:
                index = 0;
                multiplier = 1;
                break;
            case Gdk.KEY_Up:
                index = 1;
                multiplier = -1;
                break;
            case Gdk.KEY_Down:
                index = 1;
                multiplier = 1;
                break;
            }
            let newDistance = null;
            let newItem = null;
            for (const item of this._fileList) {
                const itemCoordinates = item.getCoordinates();
                if ((selectedCoordinates[index] * multiplier) >= (itemCoordinates[index] * multiplier))
                    continue;

                const distance = Math.pow(selectedCoordinates[0] - itemCoordinates[0], 2) + Math.pow(selectedCoordinates[1] - itemCoordinates[1], 2);
                if ((newDistance === null) || (newDistance > distance)) {
                    newDistance = distance;
                    newItem = item;
                }
            }
            if (newItem === null) {
                newItem = selected;
            } else {
                selected.isKeyboardSelected = false;
                if (isCtrl || isShift)
                    selected.setSelected();
            }
            newItem.isKeyboardSelected = true;
            this._lastSelected = newItem;
            return false;
        }
        return false;
    }

    onKeyPress(keyval, keycode, state, grid, timestamp) {
        if (this._popupCounter !== 0)
            return false;
        const isCtrl = (state & Gdk.ModifierType.CONTROL_MASK) !== 0;
        const isShift = (state & Gdk.ModifierType.SHIFT_MASK) !== 0;
        const isAlt = (state & Gdk.ModifierType.MOD1_MASK) !== 0;
        const selection = this.getCurrentSelection(false);
        if (keyval === Gdk.KEY_Home) {
            this._setIconAsSelected(this._getTopLeftIcon());
            return true;
        } else if (keyval === Gdk.KEY_End) {
            this._setIconAsSelected(this._getBottomRightIcon());
            return true;
        } else if (isCtrl && (keyval === Gdk.KEY_space)) {
            const selected = this._getCurrentKeyboardIcon();
            if (selected !== null) {
                selected.toggleSelected();
                return true;
            }
        } else if (isCtrl && isShift && ((keyval === Gdk.KEY_Z) || (keyval === Gdk.KEY_z))) {
            this._doRedo();
            return true;
        } else if (isCtrl && ((keyval === Gdk.KEY_Z) || (keyval === Gdk.KEY_z))) {
            this.doUndo();
            return true;
        } else if (isCtrl && ((keyval === Gdk.KEY_C) || (keyval === Gdk.KEY_c))) {
            this.doCopy();
            return true;
        } else if (isCtrl && ((keyval === Gdk.KEY_X) || (keyval === Gdk.KEY_x))) {
            this.doCut();
            return true;
        } else if (isCtrl && ((keyval === Gdk.KEY_V) || (keyval === Gdk.KEY_v))) {
            this.doPaste(true).catch(e => {
                console.log(`Error doing paste from keyboard: ${e.message}\n${e.stack}`);
            }); ;
            return true;
        } else if (isAlt && (keyval === Gdk.KEY_Return)) {
            const currentSelection = this.getCurrentSelection(true);
            DBusUtils.RemoteFileOperations.ShowItemPropertiesRemote(currentSelection, Gdk.CURRENT_TIME);
            return true;
        } else if (keyval === Gdk.KEY_Return) {
            if (selection && (selection.length === 1)) {
                selection[0].doOpen(timestamp);
                return true;
            }
        } else if (keyval === Gdk.KEY_F2) {
            if (selection && (selection.length === 1)) {
                // Support renaming other grids file items.
                this.doRename(selection[0], false);
                return true;
            }
        } else if (selection && keyval === Gdk.KEY_space) {
            // Support previewing other grids file items.
            DBusUtils.RemoteFileOperations.ShowFileRemote(selection[0].uri, '', true, '');
            return true;
        } else if (isCtrl && ((keyval === Gdk.KEY_A) || (keyval === Gdk.KEY_a))) {
            this.selectAll();
            return true;
        } else if (keyval === Gdk.KEY_F5) {
            this._updateDesktop().catch(e => {
                print(`Exception while updating Desktop after pressing F5: ${e.message}\n${e.stack}`);
            });
            return true;
        } else if (isCtrl && ((keyval === Gdk.KEY_H) || (keyval === Gdk.KEY_h))) {
            Prefs.gtkSettings.set_boolean('show-hidden', !this._showHidden);
            return true;
        } else if (isCtrl && ((keyval === Gdk.KEY_F) || (keyval === Gdk.KEY_f))) {
            this.findFiles(grid.Window);
            return true;
        } else if (keyval === Gdk.KEY_Escape) {
            this.unselectAll();
            if (this.searchString)
                this.searchString = null;

            return true;
        } else if ((keyval === Gdk.KEY_Menu) || ((keyval === Gdk.KEY_F10) && isShift)) {
            if (selection)
                this._fileItemMenu.showMenu(selection[0]);
            else
                this._desktopMenu.showDesktopMenu(0, 0, this._desktops[0]._container);

            return true;
        } else if (isCtrl && (keyval === Gdk.KEY_plus)) {
            Prefs.increaseIconSize();
            return true;
        } else if (isCtrl && (keyval === Gdk.KEY_minus)) {
            Prefs.decreaseIconSize();
            return true;
        } else {
            if (this.ignoreKeys.includes(keyval))
                return false;

            const key = String.fromCharCode(Gdk.keyval_to_unicode(keyval));
            if (this.keypressTimeoutID && this.searchString)
                this.searchString = this.searchString.concat(key);
            else
                this.searchString = key;

            if (this.searchString !== '') {
                const found = this.scanForFiles(this.searchString, false);
                if (found) {
                    if ((this.getNumberOfSelectedItems() >= 1) && !this.keypressTimeoutID) {
                        const windowError = new ShowErrorPopup.ShowErrorPopup(
                            _('Clear Current Selection before New Search'),
                            null,
                            true);
                        windowError.timeoutClose(2000);
                        return true;
                    }
                    this._refreshSearchTimeout();
                    this.findFiles(grid.Window, this.searchString);
                }
            }
            return true;
        }
        return false;
    }

    async updateClipboard() {
        this._clipboardFiles = null;
        const clipboardData = await dndClipboardUtils.readClipboard([Enums.DndTargetInfo.GNOME_CLIPBOARD, Enums.DndTargetInfo.URI_LIST]);
        if (clipboardData === null)
            return false;

        const data = dndClipboardUtils.processFileList(clipboardData.mimetype, clipboardData.data);
        if (!['cut', 'copy'].includes(data.action))
            return false;

        this._isCut = data.action === 'cut';
        this._clipboardFiles = data.files;
        return true;
    }

    async doPaste(refresh) {
        if (refresh)
            await this.updateClipboard();

        if (this._clipboardFiles === null)
            return;

        const desktopDir = this._desktopDir.get_uri();
        if (this._isCut)
            DBusUtils.RemoteFileOperations.MoveURIsRemote(this._clipboardFiles, desktopDir);
        else
            DBusUtils.RemoteFileOperations.CopyURIsRemote(this._clipboardFiles, desktopDir);
    }

    unselectAll() {
        this._fileList.forEach(f => {
            f.unsetSelected();
            f.isKeyboardSelected = false;
        });
    }

    _refreshSearchTimeout() {
        if (this.keypressTimeoutID) {
            GLib.source_remove(this.keypressTimeoutID);
            this.keypressTimeoutID = null;
        }
        if (Prefs.a11YKeyboard) {
            // if the user has enabled any keyboard assistive technology,
            // disable the timeout to hide the search window
            if (Prefs.a11YKeyboard.get_boolean('stickykeys-enable') ||
                Prefs.a11YKeyboard.get_boolean('slowkeys-enable') ||
                Prefs.a11YKeyboard.get_boolean('bouncekeys-enable') ||
                Prefs.a11YKeyboard.get_boolean('mousekeys-enable'))
                return;
        }
        if (Prefs.a11YApplications) {
            // if the user has enabled the screen reader,
            // disable the timeout to hide the search window
            if (Prefs.a11YApplications.get_boolean('screen-reader-enabled'))
                return;
        }

        this.keypressTimeoutID = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 1500, () => {
            this.searchString = null;
            this.keypressTimeoutID = null;
            if (this._findFileWindow)
                this._closeFindFiles(false);

            return false;
        });
    }

    showFileMenu(fileItem, x, y) {
        this._desktopMenu.hideDesktopMenu();
        this._fileItemMenu.showMenu(fileItem, x, y);
    }

    findFiles(window, text) {
        this._findFileWindow = new Adw.Dialog({
            'title': _('Find Files on Desktop'),
        });
        const container = new Gtk.Box({
            'orientation': Gtk.Orientation.VERTICAL,
        });
        this._findFileWindow.set_child(container);
        const topBar = new Adw.HeaderBar({
            'show-title': true,
            'decoration-layout': '',
        });
        this._findFileButton = Gtk.Button.new_with_label(_('OK'));
        this._findFileButton.sensitive = false;
        topBar.pack_end(this._findFileButton);
        const cancelButton = Gtk.Button.new_with_label(_('Cancel'));
        topBar.pack_start(cancelButton);
        container.append(topBar);

        this._findFileTextArea = new Gtk.Entry({
            margin_start: 18,
            margin_end: 18,
            margin_top: 18,
            margin_bottom: 18,
        });
        container.append(this._findFileTextArea);

        this._findFileSignalManager = new SignalManager.SignalManager();
        this._findFileSignalManager.connectSignal(this._findFileTextArea, 'activate', () => {
            if (this._findFileButton.sensitive)
                this._closeFindFiles(false);
        });
        this._findFileSignalManager.connectSignal(this._findFileButton, 'clicked', () => {
            this._closeFindFiles(false);
        });
        this._findFileSignalManager.connectSignal(cancelButton, 'clicked', () => {
            this._closeFindFiles(true);
        });
        const keyController = new Gtk.EventControllerKey();
        this._findFileWindow.add_controller(keyController);
        this._findFileSignalManager.connectSignal(keyController, 'key-pressed', (controller, keyval) => {
            if (keyval === Gdk.KEY_Escape) {
                this._closeFindFiles(true);
                return true;
            }
            return false;
        });
        this._findFileSignalManager.connectSignal(this._findFileTextArea, 'changed', () => {
            if (this.scanForFiles(this._findFileTextArea.text, true)) {
                this._findFileButton.sensitive = true;
                if (this._findFileTextArea.has_css_class('not-found'))
                    this._findFileTextArea.remove_css_class('not-found');
            } else {
                this._findFileButton.sensitive = false;
                this._findFileTextArea.error_bell();
                if (!this._findFileTextArea.has_css_class('not-found'))
                    this._findFileTextArea.add_css_class('not-found');
            }
            this._refreshSearchTimeout();
        });
        this._findFileWindow.show();
        this._findFileWindow.present(window);
        this._findFileTextArea.grab_focus();
        if (text) {
            this._findFileTextArea.set_text(text);
            this._findFileTextArea.set_position(text.length);
        } else {
            this.scanForFiles(null);
        }
    }

    _closeFindFiles(cancelled) {
        if (cancelled)
            this.unselectAll();

        this._findFileSignalManager.disconnectAllSignals();
        this._findFileWindow.close();
        this._findFileWindow = null;
    }

    scanForFiles(text, setselected) {
        let found = [];
        if (text && (text !== ''))
            found = this._fileList.filter(f => f.fileName.toLowerCase().includes(text.toLowerCase()) || f._label.get_text().toLowerCase().includes(text.toLowerCase()));

        if (found.length !== 0) {
            if (setselected) {
                this.unselectAll();
                found.map(f => f.setSelected());
            }
            return true;
        } else {
            return false;
        }
    }

    selectAll() {
        for (const fileItem of this._fileList) {
            if (fileItem.isAllSelectable)
                fileItem.setSelected();
        }
    }

    _parseClipboardText(text) {
        if (text === null)
            return [false, false, null];


        const lines = text.split('\n');
        const [mime, action, ...files] = lines;

        if (mime !== 'x-special/nautilus-clipboard')
            return [false, false, null];

        if (!['copy', 'cut'].includes(action))
            return [false, false, null];

        const isCut = action === 'cut';

        /* Last line is empty due to the split */
        if (files.length <= 1)
            return [false, false, null];

        /* Remove last line */
        files.pop();

        return [true, isCut, files];
    }

    onMotion(x, y) {
        if (this.rubberBand) {
            this.x1 = Math.floor(Math.min(x, this.rubberBandInitX));
            this.x2 = Math.floor(Math.max(x, this.rubberBandInitX));
            this.y1 = Math.floor(Math.min(y, this.rubberBandInitY));
            this.y2 = Math.floor(Math.max(y, this.rubberBandInitY));
            if (this.selectionRectangle?.x === this.x1 &&
                this.selectionRectangle.y === this.y1 &&
                this.selectionRectangle.width === this.x2 - this.x1 &&
                this.selectionRectangle.height === this.y2 - this.y1)
                return;
            this.selectionRectangle = new Gdk.Rectangle({'x': this.x1, 'y': this.y1, 'width': this.x2 - this.x1, 'height': this.y2 - this.y1});
            for (const grid of this._desktops)
                grid.queue_draw();

            for (const item of this._fileList) {
                if (item.checkIntersects(this.selectionRectangle)) {
                    item.setSelected();
                    item.touchedByRubberband = true;
                } else if (item.touchedByRubberband) {
                    item.unsetSelected();
                }
            }
        }
        return false;
    }

    onCancelledMainButton() {
        this.onReleaseMainButton();
    }

    _startRubberband(x, y) {
        this.rubberBandInitX = x;
        this.rubberBandInitY = y;
        this.rubberBand = true;
        for (const item of this._fileList)
            item.touchedByRubberband = false;
    }

    selected(fileItem, action) {
        switch (action) {
        case Enums.Selection.ALONE:
            if (!fileItem.isSelected) {
                for (const item of this._fileList) {
                    if (item === fileItem)
                        item.setSelected();
                    else
                        item.unsetSelected();
                }
            }
            break;
        case Enums.Selection.WITH_SHIFT:
            fileItem.toggleSelected();
            break;
        case Enums.Selection.RIGHT_BUTTON:
            if (!fileItem.isSelected) {
                for (const item of this._fileList) {
                    if (item === fileItem)
                        item.setSelected();
                    else
                        item.unsetSelected();
                }
            }
            break;
        case Enums.Selection.ENTER:
            if (this.rubberBand)
                fileItem.setSelected();

            break;
        case Enums.Selection.RELEASE:
            for (const item of this._fileList) {
                if (item === fileItem)
                    item.setSelected();
                else
                    item.unsetSelected();
            }
            break;
        }
    }

    _removeAllFilesFromGrids() {
        if (this.dragItem)
            this.onDragEnd();
        for (const fileItem of this._fileList)
            fileItem.removeFromGrid(true);

        this._fileList = [];
    }

    async _updateDesktop() {
        if (this._readingDesktopFiles) {
            // just notify that the files changed while being read from the disk.
            this._desktopFilesChanged = true;
            if (this._desktopEnumerateCancellable && !this._forceDraw) {
                this._desktopEnumerateCancellable.cancel();
                this._desktopEnumerateCancellable = null;
            }
            return;
        }

        this._readingDesktopFiles = true;
        this._forceDraw = false;
        this._lastDesktopUpdateRequest = GLib.get_monotonic_time();
        try {
            let fileList = [];
            /* eslint-disable no-await-in-loop */
            while (true) {
                this._desktopFilesChanged = false;
                if (!this._desktopDir.query_exists(null)) {
                    fileList = [];
                    break;
                }
                fileList = await this._doReadAsync();
                if (this._forcedExit) {
                    for (const item of fileList ?? [])
                        item._onDestroy();
                    return;
                }

                if (fileList !== null) {
                    if (!this._desktopFilesChanged)
                        break;

                    if (this._forceDraw) {
                        this._drawDesktop(fileList);
                        this._lastDesktopUpdateRequest = GLib.get_monotonic_time();
                    } else {
                        // Destroy the unused FileItems to prevent memory leak
                        for (const item of fileList)
                            item._onDestroy();
                    }
                }
                await DesktopIconsUtil.waitDelayMs(100);
                this._forceDraw = (GLib.get_monotonic_time() - this._lastDesktopUpdateRequest) > 1000000;
            }
            this._drawDesktop(fileList);
        } finally {
            this._readingDesktopFiles = false;
            this._forceDraw = false;
        }
    }

    async _doReadAsync() {
        if (this._desktopEnumerateCancellable)
            this._desktopEnumerateCancellable.cancel();

        const cancellable = new Gio.Cancellable();
        this._desktopEnumerateCancellable = cancellable;
        let fileEnum = null;
        const fileList = [];
        let complete = false;
        try {
            fileEnum = await this._desktopDir.enumerate_children_async_promise(
                Enums.DEFAULT_ATTRIBUTES,
                Gio.FileQueryInfoFlags.NONE,
                GLib.PRIORITY_DEFAULT,
                cancellable);
            if (this._desktopFilesChanged && !this._forceDraw)
                return null;
            for (const [newFolder, extras] of DesktopIconsUtil.getExtraFolders()) {
                try {
                    fileList.push(new FileItem.FileItem(this,
                        newFolder,
                        newFolder.query_info(Enums.DEFAULT_ATTRIBUTES, Gio.FileQueryInfoFlags.NONE, null),
                        extras,
                        null));
                } catch (e) {
                    print(`Failed with ${e.message} while adding extra folder ${newFolder.get_uri()}\n${e.stack}`);
                }
            }
            let firstBatch = true;
            while (true) {
                let batch;
                let lastBatch = false;
                if (firstBatch) {
                    // Small desktops finish without a second async round trip.
                    batch = [];
                    for (let i = 0; i < 100; i++) {
                        const info = fileEnum.next_file(cancellable);
                        if (!info) {
                            lastBatch = true;
                            break;
                        }
                        batch.push(info);
                    }
                    firstBatch = false;
                } else {
                    // Yield between batches on large desktops. Enumerators cannot run
                    // concurrent next_files_async calls.
                    batch = await fileEnum.next_files_async_promise(200, GLib.PRIORITY_DEFAULT, cancellable);
                }
                if (!batch.length)
                    break;
                for (const info of batch) {
                    const fileItem = new FileItem.FileItem(this,
                        fileEnum.get_child(info),
                        info,
                        Enums.FileType.NONE,
                        null);
                    if (fileItem.isHidden && !this._showHidden) {
                        /* if there are hidden files in the desktop and the user doesn't want to
                            show them, remove the coordinates. This ensures that if the user enables
                            showing them, they won't fight with other icons for the same place
                        */
                        if (fileItem.savedCoordinates)
                            fileItem.savedCoordinates = null;
                        fileItem._onDestroy();
                        continue;
                    }
                    fileList.push(fileItem);
                    if (fileItem.dropCoordinates === null) {
                        const basename = fileItem.file.get_basename();
                        if (basename in this._pendingDropFiles) {
                            fileItem.dropCoordinates = this._pendingDropFiles[basename];
                            delete this._pendingDropFiles[basename];
                        }
                    }
                }
                if (this._desktopFilesChanged && !this._forceDraw)
                    return null;
                if (lastBatch)
                    break;
            }
            for (const [newFolder, extras, volume] of DesktopIconsUtil.getMounts(this._volumeMonitor)) {
                try {
                    fileList.push(new FileItem.FileItem(this,
                        newFolder,
                        newFolder.query_info(Enums.DEFAULT_ATTRIBUTES, Gio.FileQueryInfoFlags.NONE, null),
                        extras,
                        volume));
                } catch (e) {
                    print(`Failed with ${e} while adding volume ${newFolder}`);
                }
            }
            // On a fresh desktop, place Home, RAMDrive, then Trash.
            // Saved icon coordinates still take precedence when a user moves them.
            const ramDriveIndex = fileList.findIndex(item =>
                item._fileExtra === Enums.FileType.NONE &&
                item.fileName === 'RAMDrive' &&
                item.file.get_parent()?.equal(this._desktopDir));
            const trashIndex = fileList.findIndex(item =>
                item._fileExtra === Enums.FileType.USER_DIRECTORY_TRASH);
            if (ramDriveIndex >= 0 && trashIndex >= 0) {
                const [ramDrive] = fileList.splice(ramDriveIndex, 1);
                fileList.splice(fileList.findIndex(item =>
                    item._fileExtra === Enums.FileType.USER_DIRECTORY_TRASH), 0, ramDrive);
            }
            complete = true;
            return fileList;
        } catch (e) {
            if (cancellable.is_cancelled())
                return null;
            throw e;
        } finally {
            if (this._desktopEnumerateCancellable === cancellable)
                this._desktopEnumerateCancellable = null;
            if (fileEnum && !fileEnum.is_closed()) {
                try {
                    fileEnum.close(null);
                } catch (e) {
                    print(`Failed to close desktop enumerator: ${e.message}`);
                }
            }
            if (!complete) {
                for (const item of fileList)
                    item._onDestroy();
            }
        }
    }

    _drawDesktop(fileList) {
        // Clear stacking data that references items about to be destroyed
        this._allFileList = null;
        this.stackInitialCoordinates = null;
        // A drop starts a new selection. Restoring Home or Trash alongside
        // a browser image would disable Move to Trash and hide its Gdk.FileList.
        const dropped = fileList.filter(item => item.dropCoordinates && !item.isSpecial);
        const selected = new Set((dropped.length ? dropped : this._fileList.filter(item => item.isSelected))
            .map(item => item.uri));
        const focused = dropped.length ? null : this._getCurrentKeyboardIcon()?.uri;
        this._removeAllFilesFromGrids();
        this._fileList = fileList;
        for (const item of fileList) {
            if (selected.has(item.uri))
                item.setSelected();
            if (focused && item.uri === focused)
                item.isKeyboardSelected = true;
        }
        this._placeAllFilesOnGrids();
        if (this._renameWindow)
            this._renameWindow.updateFileItem(this.getFileItemFromURI(this._renamingFile));
        if (this._entrancePending && this._fileList.length && !this._entranceTimeoutId) {
            // Let GTK paint the icons at their final grid coordinates before revealing them.
            this._entranceTimeoutId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 120, () => {
                this._entranceTimeoutId = 0;
                this._entrancePending = false;
                for (const item of this._fileList)
                    item.container?.remove_css_class('infinity-entrance');
                return GLib.SOURCE_REMOVE;
            });
        }
        this._fileItemMenu.refreshedIcons();
    }

    _placeAllFilesOnGrids(redisplay = false) {
        this.keepStacked = Prefs.desktopSettings.get_boolean('keep-stacked');
        this.keepArranged = Prefs.desktopSettings.get_boolean('keep-arranged');
        this.sortSpecialFolders = Prefs.desktopSettings.get_boolean('sort-special-folders');
        if (this.keepStacked)
            this.doStacks(redisplay);
        else if (this.keepArranged)
            this.doSorts();
        else
            this._addFilesToDesktop(this._fileList, Enums.StoredCoordinates.PRESERVE);
        // Persist actual grid positions after fallback placement. The previous
        // multi-monitor layout remains available even if icons move on a laptop.
        for (const item of this._fileList)
            item.rememberMonitorPosition?.();
    }

    _addFilesToDesktop(fileList, storeMode) {
        if (this._desktops.length === 0)
            return;

        const outOfDesktops = [];
        const notAssignedYet = [];

        // First, add those icons that fit in the current desktops
        for (const fileItem of fileList) {
            if (fileItem.savedCoordinates === null) {
                notAssignedYet.push(fileItem);
                continue;
            }
            if (fileItem.dropCoordinates !== null)
                fileItem.dropCoordinates = null;

            const [itemX, itemY] = fileItem.savedCoordinates;
            let addedToDesktop = false;
            for (const desktop of this._desktops) {
                if (desktop.getDistance(itemX, itemY) === 0) {
                    addedToDesktop = true;
                    desktop.addFileItemCloseTo(fileItem, itemX, itemY, storeMode);
                    break;
                }
            }
            if (!addedToDesktop)
                outOfDesktops.push(fileItem);
        }
        // Now, assign those icons that are outside the current desktops,
        // but have assigned coordinates
        for (const fileItem of outOfDesktops) {
            let minDistance = -1;
            const [itemX, itemY] = fileItem.savedCoordinates;
            let newDesktop = null;
            for (const desktop of this._desktops) {
                const distance = desktop.getDistance(itemX, itemY);
                if (distance === -1)
                    continue;

                if ((minDistance === -1) || (distance < minDistance)) {
                    minDistance = distance;
                    newDesktop = desktop;
                }
            }
            if (newDesktop === null) {
                print('Not enough space to add icons');
                break;
            } else {
                newDesktop.addFileItemCloseTo(fileItem, itemX, itemY, storeMode);
            }
        }
        // Finally, assign those icons that still don't have coordinates
        for (const fileItem of notAssignedYet) {
            let x, y;
            if (fileItem.dropCoordinates === null) {
                if (this._primaryScreen !== null) {
                    x = this._primaryScreen.x + (this._primaryScreen.marginLeft ?? 0);
                    y = this._primaryScreen.y + (this._primaryScreen.marginTop ?? 0);
                } else {
                    x = 0;
                    y = 0;
                }
                storeMode = Enums.StoredCoordinates.ASSIGN;
            } else {
                [x, y] = fileItem.dropCoordinates;
                fileItem.dropCoordinates = null;
                storeMode = Enums.StoredCoordinates.OVERWRITE;
            }
            // try first in the designated desktop
            let assigned = false;
            for (const desktop of this._desktops) {
                if (desktop.getDistance(x, y) === 0) {
                    desktop.addFileItemCloseTo(fileItem, x, y, storeMode);
                    assigned = true;
                    break;
                }
            }
            if (assigned)
                continue;

            // if there is no space in the designated desktop, try in another
            for (const desktop of this._desktops) {
                if (desktop.getDistance(x, y) !== -1) {
                    desktop.addFileItemCloseTo(fileItem, x, y, storeMode);
                    break;
                }
            }
        }
    }

    _updateWritableByOthers() {
        const info = this._desktopDir.query_info(Gio.FILE_ATTRIBUTE_UNIX_MODE,
            Gio.FileQueryInfoFlags.NONE,
            null);
        this.unixMode = info.get_attribute_uint32(Gio.FILE_ATTRIBUTE_UNIX_MODE);
        const writableByOthers = (this.unixMode & Enums.S_IWOTH) !== 0;
        if (writableByOthers !== this.writableByOthers) {
            this.writableByOthers = writableByOthers;
            if (this.writableByOthers)
                print('desktop-icons: Desktop is writable by others - will not allow launching any desktop files');

            return true;
        } else {
            return false;
        }
    }

    _updateDesktopIfChanged(file, otherFile, eventType) {
        if (eventType === Gio.FileMonitorEvent.CHANGED) {
            // use only CHANGES_DONE_HINT
            return;
        }
        if (!this._showHidden && (file.get_basename()[0] === '.')) {
            // If the file is not visible, we don't need to refresh the desktop
            // Unless it is a hidden file being renamed to visible
            if (!otherFile || (otherFile.get_basename()[0] === '.'))
                return;
        }
        switch (eventType) {
        case Gio.FileMonitorEvent.MOVED_IN:
        case Gio.FileMonitorEvent.MOVED_CREATED:
            /* Remove the coordinates that could exist to avoid conflicts between
                       files that are already in the desktop and the new one
                     */
            try {
                const info = new Gio.FileInfo();
                this._clearCoordinatesAttribute(info);
                file.set_attributes_from_info(info, Gio.FileQueryInfoFlags.NONE, null);
            } catch { } // can happen if a file is created and deleted very fast
            break;
        case Gio.FileMonitorEvent.ATTRIBUTE_CHANGED:
            /* The desktop is what changed, and not a file inside it */
            if (file.get_uri() === this._desktopDir.get_uri()) {
                if (this._updateWritableByOthers()) {
                    this._updateDesktop().catch(e => {
                        print(`Exception while updating Desktop from Directory Monitor Attribute Change: ${e.message}\n${e.stack}`);
                    });
                }
                return;
            }
            break;
        }
        this._updateDesktop().catch(e => {
            print(`Exception while updating Desktop from Directory Monitor: ${e.message}\n${e.stack}`);
        });
    }

    _getClipboardText() {
        const selection = this.getCurrentSelection(true);
        if (selection)
            return new GLib.Variant('as', selection);
        else
            return new GLib.Variant('as', []);
    }

    doCopy() {
        dndClipboardUtils.manageCutCopy({copy: true, fileList: this.getCurrentSelection(false)});
    }

    doCut() {
        dndClipboardUtils.manageCutCopy({copy: false, fileList: this.getCurrentSelection(false)});
    }

    doTrash() {
        const selection = this._fileList.filter(i => (i.isSelected || i.isKeyboardSelected) && !i.isSpecial).map(i =>
            i.file.get_uri());

        if (selection.length)
            DBusUtils.RemoteFileOperations.TrashURIsRemote(selection);
    }

    doDeletePermanently() {
        const toDelete = this._fileList.filter(i => (i.isSelected || i.isKeyboardSelected) && !i.isSpecial).map(i =>
            i.file.get_uri());

        if (!toDelete.length) {
            if (this._fileList.some(i => (i.isSelected || i.isKeyboardSelected) && i.isTrash))
                this.doEmptyTrash();

            return;
        }

        DBusUtils.RemoteFileOperations.DeleteURIsRemote(toDelete);
    }

    doEmptyTrash(askConfirmation = true) {
        DBusUtils.RemoteFileOperations.EmptyTrashRemote(askConfirmation);
    }

    checkIfSpecialFilesAreSelected() {
        for (const item of this._fileList) {
            if (item.isSelected && item.isSpecial)
                return true;
        }
        return false;
    }

    checkIfDirectoryIsSelected() {
        for (const item of this._fileList) {
            if ((item.isSelected || item.isKeyboardSelected) && item.isDirectory)
                return true;
        }
        return false;
    }

    getCurrentSelection(getUri = false) {
        const listToTrash = [];
        for (const fileItem of this._fileList) {
            if (fileItem.isSelected || fileItem.isKeyboardSelected) {
                if (getUri)
                    listToTrash.push(fileItem.file.get_uri());
                else
                    listToTrash.push(fileItem);
            }
        }
        if (listToTrash.length !== 0)
            return listToTrash;
        else
            return null;
    }

    getNumberOfSelectedItems() {
        let count = 0;
        for (const item of this._fileList) {
            if (item.isSelected || item.isKeyboardSelected)
                count++;
        }
        return count;
    }

    getFileItemFromURI(uri) {
        for (const item of this._fileList) {
            if (uri === item.uri)
                return item;
        }
        return null;
    }

    doRename(fileItem, allowReturnOnSameName) {
        if (!fileItem || !fileItem.canRename)
            return;

        this.unselectAll();
        if (!this._renameWindow) {
            this._renamingFile = fileItem.uri;
            this._renameWindow = new AskRenamePopup.AskRenamePopup(this, fileItem, allowReturnOnSameName, () => {
                this._renameWindow = null;
                this.newFolderDoRename = null;
                this._renamingFile = null;
            });
        }
    }

    fileExistsOnDesktop(searchName) {
        const listOfFileNamesOnDesktop = this.updateFileList().map(f => f.fileName);
        if (listOfFileNamesOnDesktop.includes(searchName))
            return true;
        else
            return false;
    }

    getDesktopUniqueFileName(fileName) {
        const fileParts = DesktopIconsUtil.getFileExtensionOffset(fileName);
        let i = 0;
        let newName = fileName;

        while (this.fileExistsOnDesktop(newName)) {
            i += 1;
            newName = `${fileParts.basename} ${i}${fileParts.extension}`;
        }
        return newName;
    }

    doNewFolder(position = null, suggestedName = null, opts = {rename: true}) {
        this.unselectAll();

        if (!position)
            position = [this._clickX, this._clickY];


        const baseName = suggestedName ? suggestedName : _('New Folder');
        const newName = this.getDesktopUniqueFileName(baseName);

        if (newName) {
            const dir = DesktopIconsUtil.getDesktopDir().get_child(newName);
            try {
                dir.make_directory(null);
                const info = new Gio.FileInfo();
                info.set_attribute_string('metadata::nautilus-drop-position', `${position.join(',')}`);
                this._clearCoordinatesAttribute(info);
                dir.set_attributes_from_info(info, Gio.FileQueryInfoFlags.NONE, null);
            } catch (e) {
                console.error(e, 'Failed to create folder');
                const header = _('Folder Creation Failed');
                const text = _('Error while trying to create a Folder');
                this.dbusManager.doNotify(header, text);
                if (position || suggestedName)
                    return null;

                return null;
            }
            if (opts.rename)
                this.newFolderDoRename = newName;

            if (position || suggestedName)
                return dir.get_uri();
        }
        return null;
    }


    doStacks(restack) {
        const selected = this._getCurrentKeyboardIcon()?.uri;
        if (restack) {
            for (const fileItem of this._fileList)
                fileItem.removeFromGrid(false);
        }
        if (!this.stackInitialCoordinates && !this._allFileList) {
            this._allFileList = [];
            this._saveStackInitialCoordinates();
            restack = false;
        }
        this._sortAllFilesFromGridsByKindStacked(restack);
        this._reassignFilesToDesktop();
        if (selected) {
            this._fileList.forEach(icon => {
                icon.isKeyboardSelected = icon.uri === selected;
            });
        }
    }

    _unstack() {
        if (this.stackInitialCoordinates && this._allFileList) {
            this._fileList.forEach(f => f.removeFromGrid(false));
            this._restoreStackInitialCoordinates();
            this._fileList = this._allFileList;
            this._allFileList = null;
            if (this.keepArranged)
                this.doSorts();
            else
                this._addFilesToDesktop(this._fileList, Enums.StoredCoordinates.PRESERVE);
        }
    }

    _saveStackInitialCoordinates() {
        this.stackInitialCoordinates = [];
        for (const fileItem of this._fileList)
            this.stackInitialCoordinates.push([fileItem.fileName, fileItem.savedCoordinates]);
    }

    _restoreStackInitialCoordinates() {
        if (this.stackInitialCoordinates && this.stackInitialCoordinates.length !== 0) {
            this._allFileList.forEach(fileItem => {
                this.stackInitialCoordinates.forEach(savedItem => {
                    if (savedItem[0] === fileItem.fileName)
                        fileItem.savedCoordinates = savedItem[1];
                });
            });
        }
        this.stackInitialCoordinates = null;
    }

    _makeStackTopMarkerFolder(type, list) {
        const stackAttribute = type.split('/')[1];
        const fileItem = new stackItem.stackItem(
            this,
            stackAttribute,
            type,
            Enums.FileType.STACK_TOP
        );
        list.push(fileItem);
    }

    _sortAllFilesFromGridsByKindStacked(restack) {
        /**
         *
         */
        function determineStackTopSizeOrTime() {
            for (const item of otherFiles) {
                if (item.isStackMarker) {
                    for (const unstackitem of stackedFiles) {
                        if (item.attributeContentType === unstackitem.attributeContentType) {
                            item.size = unstackitem.fileSize;
                            item.time = unstackitem.modifiedTime;
                            break;
                        }
                    }
                }
            }
        }

        const specialFiles = [];
        const directoryFiles = [];
        const validDesktopFiles = [];
        let otherFiles = [];
        const stackedFiles = [];
        const newFileList = [];
        const stackTopMarkerFolderList = [];
        const unstackList = Prefs.getUnstackList();
        if (this._allFileList && restack)
            this._fileList = this._allFileList;

        this._sortByName(this._fileList);
        for (const fileItem of this._fileList) {
            if (fileItem.isSpecial) {
                specialFiles.push(fileItem);
                continue;
            }
            if (fileItem.isDirectory) {
                directoryFiles.push(fileItem);
                continue;
            }
            if (fileItem._isValidDesktopFile) {
                validDesktopFiles.push(fileItem);
                continue;
            } else {
                const type = fileItem.attributeContentType;
                let stacked = false;
                for (const item of otherFiles) {
                    if (type === item.attributeContentType) {
                        stackedFiles.push(fileItem);
                        stacked = true;
                    }
                }
                if (!stacked) {
                    fileItem.isStackTop = true;
                    otherFiles.push(fileItem);
                }
                continue;
            }
        }
        for (const a of otherFiles) {
            let instack = false;
            for (const c of stackedFiles) {
                if (c.attributeContentType === a.attributeContentType) {
                    instack = true;
                    break;
                }
            }
            if (!instack)
                a.stackUnique = true;

            continue;
        }
        for (const item of otherFiles) {
            if (!item.stackUnique) {
                this._makeStackTopMarkerFolder(item.attributeContentType, stackTopMarkerFolderList);
                item.isStackTop = false;
                stackedFiles.push(item);
            }
            if (item.stackUnique)
                stackTopMarkerFolderList.push(item);

            item.updateIcon();
        }
        otherFiles = [];
        this._sortByName(specialFiles);
        this._sortByName(directoryFiles);
        this._sortByName(validDesktopFiles);
        this._sortByKindByName(stackedFiles);
        this._sortByKindByName(stackTopMarkerFolderList);
        otherFiles.push(...specialFiles);
        otherFiles.push(...validDesktopFiles);
        otherFiles.push(...directoryFiles);
        otherFiles.push(...stackTopMarkerFolderList);
        /**
         *
         * @param {FileItem} a
         * @param {FileItem} b
         */
        function bySize(a, b) {
            return a.fileSize - b.fileSize;
        }
        /**
         *
         * @param {FileItem} a
         * @param {FileItem} b
         */
        function byTime(a, b) {
            return a._modifiedTime - b._modifiedTime;
        }
        switch (Prefs.getSortOrder()) {
        case Enums.SortOrder.NAME:
            this._sortByName(otherFiles);
            break;
        case Enums.SortOrder.DESCENDINGNAME:
            this._sortByName(otherFiles);
            otherFiles.reverse();
            this._sortByName(stackedFiles);
            stackedFiles.reverse();
            break;
        case Enums.SortOrder.MODIFIEDTIME:

            stackedFiles.sort(byTime);
            determineStackTopSizeOrTime();
            otherFiles.sort(byTime);
            break;
        case Enums.SortOrder.KIND:
            break;
        case Enums.SortOrder.SIZE:
            stackedFiles.sort(bySize);
            determineStackTopSizeOrTime();
            otherFiles.sort(bySize);
            break;
        default:
            break;
        }
        for (const item of otherFiles) {
            newFileList.push(item);
            const itemtype = item.attributeContentType;
            for (const unstackitem of stackedFiles) {
                if (unstackList.includes(unstackitem.attributeContentType) && (unstackitem.attributeContentType === itemtype))
                    newFileList.push(unstackitem);
            }
        }
        if (this._allFileList)
            this._allFileList = this._fileList;

        this._fileList = newFileList;
    }

    _sortByName(fileList) {
        /**
         *
         * @param {FileItem} a
         * @param {FileItem} b
         */
        function byName(a, b) {
            // sort by label name instead of the the fileName or displayName so that the "Home" folder is sorted in the correct order
            // alphabetical sort taking into account accent characters & locale, natural language sort for numbers, ie 10.etc before 2.etc
            // other options for locale are best fit, or by specifying directly in function below for translators
            return a._label.get_text().localeCompare(b._label.get_text(), {sensitivity: 'accent', numeric: 'true', localeMatcher: 'lookup'});
        }
        fileList.sort(byName);
    }

    _sortByKindByName(fileList) {
        /**
         *
         * @param {FileItem} a
         * @param {FileItem} b
         */
        function byKindByName(a, b) {
            return a.attributeContentType.localeCompare(b.attributeContentType) ||
                a._label.get_text().localeCompare(b._label.get_text(), {sensitivity: 'accent', numeric: 'true', localeMatcher: 'lookup'});
        }
        fileList.sort(byKindByName);
    }

    _sortAllFilesFromGridsByName(order) {
        this._sortByName(this._fileList);
        if (order === Enums.SortOrder.DESCENDINGNAME)
            this._fileList.reverse();

        this._reassignFilesToDesktop();
    }

    sortAllFilesFromGridsByPosition() {
        if (this.keepArranged)
            return;

        this._fileList.map(f => f.removeFromGrid(false));
        const cornerInversion = Prefs.getStartCorner();
        if (!cornerInversion[0] && !cornerInversion[1]) {
            this._fileList.sort((a, b) => {
                if (a._x1 < b._x1)
                    return -1;

                if (a._x1 > b._x1)
                    return 1;

                if (a._y1 < b._y1)
                    return -1;

                if (a._y1 > b._y1)
                    return 1;

                return 0;
            });
        }
        if (cornerInversion[0] && cornerInversion[1]) {
            this._fileList.sort((a, b) => {
                if (a._x1 < b._x1)
                    return 1;

                if (a._x1 > b._x1)
                    return -1;

                if (a._y1 < b._y1)
                    return 1;

                if (a._y1 > b._y1)
                    return -1;

                return 0;
            });
        }
        if (cornerInversion[0] && !cornerInversion[1]) {
            this._fileList.sort((a, b) => {
                if (a._x1 < b._x1)
                    return 1;

                if (a._x1 > b._x1)
                    return -1;

                if (a._y1 < b._y1)
                    return -1;

                if (a._y1 > b._y1)
                    return 1;

                return 0;
            });
        }
        if (!cornerInversion[0] && cornerInversion[1]) {
            this._fileList.sort((a, b) => {
                if (a._x1 < b._x1)
                    return -1;

                if (a._x1 > b._x1)
                    return 1;

                if (a._y1 < b._y1)
                    return 1;

                if (a._y1 > b._y1)
                    return -1;

                return 0;
            });
        }
        this._reassignFilesToDesktop();
    }

    _sortAllFilesFromGridsByModifiedTime() {
        /**
         *
         * @param {FileItem} a
         * @param {FileItem} b
         */
        function byTime(a, b) {
            return a._modifiedTime - b._modifiedTime;
        }
        this._fileList.sort(byTime);
        this._reassignFilesToDesktop();
    }

    _sortAllFilesFromGridsBySize() {
        /**
         *
         * @param {FileItem} a
         * @param {FileItem} b
         */
        function bySize(a, b) {
            return a.fileSize - b.fileSize;
        }
        this._fileList.sort(bySize);
        this._reassignFilesToDesktop();
    }

    _sortAllFilesFromGridsByKind() {
        const specialFiles = [];
        const directoryFiles = [];
        const validDesktopFiles = [];
        const otherFiles = [];
        const newFileList = [];
        for (const fileItem of this._fileList) {
            if (fileItem._isSpecial) {
                specialFiles.push(fileItem);
                continue;
            }
            if (fileItem._isDirectory) {
                directoryFiles.push(fileItem);
                continue;
            }
            if (fileItem._isValidDesktopFile) {
                validDesktopFiles.push(fileItem);
                continue;
            } else {
                otherFiles.push(fileItem);
                continue;
            }
        }
        this._sortByName(specialFiles);
        this._sortByName(directoryFiles);
        this._sortByName(validDesktopFiles);
        this._sortByKindByName(otherFiles);
        newFileList.push(...specialFiles);
        newFileList.push(...validDesktopFiles);
        newFileList.push(...directoryFiles);
        newFileList.push(...otherFiles);
        if (this._fileList.length === newFileList.length)
            this._fileList = newFileList;

        this._reassignFilesToDesktop();
    }

    _reassignFilesToDesktop() {
        if (!this.sortSpecialFolders) {
            this._reassignFilesToDesktopPreserveSpecialFiles();
            return;
        }
        for (const fileItem of this._fileList) {
            fileItem.savedCoordinates = null;
            fileItem.dropCoordinates = null;
        }
        this._addFilesToDesktop(this._fileList, Enums.StoredCoordinates.ASSIGN);
    }

    _reassignFilesToDesktopPreserveSpecialFiles() {
        const specialFiles = [];
        const otherFiles = [];
        const newFileList = [];
        for (const fileItem of this._fileList) {
            if (fileItem._isSpecial) {
                specialFiles.push(fileItem);
                continue;
            }
            if (!fileItem._isSpecial) {
                otherFiles.push(fileItem);
                fileItem.savedCoordinates = null;
                fileItem.dropCoordinates = null;
                continue;
            }
        }
        newFileList.push(...specialFiles);
        newFileList.push(...otherFiles);
        if (this._fileList.length === newFileList.length)
            this._fileList = newFileList;

        this._addFilesToDesktop(this._fileList, Enums.StoredCoordinates.PRESERVE);
    }

    doSorts(cleargrids) {
        if (cleargrids)
            this._fileList.map(f => f.removeFromGrid(false));

        switch (Prefs.getSortOrder()) {
        case Enums.SortOrder.NAME:
            this._sortAllFilesFromGridsByName();
            break;
        case Enums.SortOrder.DESCENDINGNAME:
            this._sortAllFilesFromGridsByName(Enums.SortOrder.DESCENDINGNAME);
            break;
        case Enums.SortOrder.MODIFIEDTIME:
            this._sortAllFilesFromGridsByModifiedTime();
            break;
        case Enums.SortOrder.KIND:
            this._sortAllFilesFromGridsByKind();
            break;
        case Enums.SortOrder.SIZE:
            this._sortAllFilesFromGridsBySize();
            break;
        default:
            this._addFilesToDesktop(this._fileList, Enums.StoredCoordinates.PRESERVE);
            break;
        }
    }

    onToggleStackUnstackThisTypeClicked(type) {
        const unstackList = Prefs.getUnstackList();
        const typeInList = unstackList.includes(type);
        if (typeInList) {
            const index = unstackList.indexOf(type);
            unstackList.splice(index, 1);
        } else {
            unstackList.push(type);
        }
        Prefs.setUnstackList(unstackList);
    }
};
