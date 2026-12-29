import flet as ft

from app import PlayerApp


def main(page: ft.Page):
	PlayerApp(page)


if __name__ == "__main__":
	ft.run(main)