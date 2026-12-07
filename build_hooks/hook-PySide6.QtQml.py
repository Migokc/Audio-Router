"""Bundle the desktop QML controls, without unrelated WebEngine/3D runtimes."""
from PyInstaller.utils.hooks.qt import add_qt6_dependencies, pyside6_library_info

hiddenimports, binaries, datas = add_qt6_dependencies(__file__)
qml_binaries, qml_datas = pyside6_library_info.collect_qtqml_files()


def manager_module(entry):
    destination = str(entry[1]).replace('\\', '/')
    relative = destination.split('/qml/', 1)[-1]
    if relative.startswith('QtQuick/Controls/'):
        parts = relative.split('/')
        return len(parts) == 2 or parts[2] in ('Basic', 'impl')
    return relative == 'QtQuick' or any(relative == name or relative.startswith(name + '/')
               for name in ('QtCore', 'QtQml', 'QtQuick/Controls', 'QtQuick/Dialogs',
                            'QtQuick/Layouts', 'QtQuick/Templates', 'QtQuick/Window',
                            'QtQuick/NativeStyle', 'Qt/labs/folderlistmodel', 'Qt/labs/settings', 'Qt/labs/platform'))


binaries += [entry for entry in qml_binaries if manager_module(entry)]
datas += [entry for entry in qml_datas if manager_module(entry)]
