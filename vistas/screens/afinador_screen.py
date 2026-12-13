"""
Pantalla dedicada del afinador de guitarra de 6 cuerdas.
"""

from kivy.uix.screenmanager import Screen
from kivymd.app import MDApp


class AfinadorScreen(Screen):
    def on_enter(self):
        app = MDApp.get_running_app()
        if app is not None:
            app.entrar_afinador()

    def on_pre_leave(self):
        app = MDApp.get_running_app()
        if app is not None:
            app.salir_afinador()
