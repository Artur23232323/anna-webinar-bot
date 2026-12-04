from aiogram.fsm.state import State, StatesGroup


class CourseStates(StatesGroup):
    waiting_homework = State()
    adding_homework = State()
    waiting_difficulties = State()
    adding_difficulties = State()
