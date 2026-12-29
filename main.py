import flet as ft
import os
import sys

from app import PlayerApp

base = getattr(sys, "_MEIPASS", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
os.environ["PATH"] = base + os.pathsep + os.environ["PATH"]

def main(page: ft.Page):
	PlayerApp(page)


if __name__ == "__main__":
	ft.run(main)