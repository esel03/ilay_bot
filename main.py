import os
import logging
import uuid
import time
from datetime import datetime
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.utils.keyboard import ReplyKeyboardBuilder
from dotenv import load_dotenv
from sqlalchemy import create_engine, Column, Integer, String, Text, ForeignKey, DateTime
from sqlalchemy.orm import declarative_base, sessionmaker, relationship

# Настройка логирования
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Загрузка переменных окружения
load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")
FORWARD_CHAT_ID = os.getenv("FORWARD_CHAT_ID")


if not BOT_TOKEN:
    logger.error("Не найден BOT_TOKEN в переменных окружения!")
    exit(1)

# Инициализация бота и диспетчера
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# Конфигурация путей
IMAGES_DIR = "../images"

# Создаем папку для изображений
if not os.path.exists(IMAGES_DIR):
    os.makedirs(IMAGES_DIR)
    logger.info(f"Создана папка для изображений: {IMAGES_DIR}")

# SQLAlchemy setup
Base = declarative_base()
DATABASE_URL = "sqlite:///appeals.db"
engine = create_engine(DATABASE_URL, echo=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


# Определение моделей
class Appeal(Base):
    __tablename__ = 'appeals'

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=False)
    username = Column(String(100))
    first_name = Column(String(100))
    last_name = Column(String(100))
    text = Column(Text)
    timestamp = Column(DateTime, default=datetime.utcnow)

    images = relationship("Image", back_populates="appeal")


class Image(Base):
    __tablename__ = 'images'

    id = Column(Integer, primary_key=True, index=True)
    appeal_id = Column(Integer, ForeignKey('appeals.id'), nullable=False)
    file_id = Column(String(255))
    file_path = Column(String(255))
    original_filename = Column(String(255))

    appeal = relationship("Appeal", back_populates="images")


# Создание таблиц
Base.metadata.create_all(bind=engine)


# Состояния FSM
class DialogState(StatesGroup):
    waiting_for_content = State()


# Создание основной клавиатуры
def main_keyboard():
    builder = ReplyKeyboardBuilder()
    builder.button(text="📝 Начать обращение")
    builder.button(text="💾 Сохранить обращение")
    builder.button(text="❌ Отменить обращение")
    builder.button(text="ℹ️ Помощь")
    builder.adjust(2)  # 2 кнопки в строке
    return builder.as_markup(resize_keyboard=True)


@dp.message(Command("start"))
async def start_command(message: types.Message):
    try:
        await message.answer(
            "👋 Добро пожаловать в чат-бот Ильи Худолея!\n"
            "Используйте кнопки ниже для создания обращений:\n"
            "Нажмите «📝 Начать обращение» чтобы начать новый диалог\n",
            reply_markup=main_keyboard()
        )
        logger.info(f"Пользователь {message.from_user.id} запустил бота")
    except Exception as e:
        logger.error(f"Ошибка в start_command: {e}")


@dp.message(F.text == "ℹ️ Помощь")
@dp.message(Command("help"))
async def help_command(message: types.Message):
    help_text = (
        "📌 <b>Инструкция по использованию бота:</b>\n\n"
        "1. Нажмите <b>«📝 Начать обращение»</b> чтобы начать новый диалог\n"
        "2. Отправьте текст вашего обращения\n"
        "3. При необходимости прикрепите фото/скриншоты\n"
        "4. Нажмите <b>«💾 Сохранить обращение»</b> когда закончите\n"
        "5. Используйте <b>«❌ Отменить обращение»</b> для отмены\n\n"
        "❓ <b>Основные команды:</b>\n"
        "/start - перезапустить бота\n"
        "/new - начать новое обращение\n"
        "/save - сохранить текущее обращение\n"
        "/cancel - отменить текущее обращение\n"
        "/help - показать эту справку"
    )
    await message.answer(help_text, parse_mode="HTML", reply_markup=main_keyboard())


@dp.message(F.text == "📝 Начать обращение")
@dp.message(Command("new"))
async def new_appeal(message: types.Message, state: FSMContext):
    try:
        # Сбрасываем предыдущее состояние
        await state.set_data({})
        await state.set_state(DialogState.waiting_for_content)
        await message.answer(
            "✍️ <b>Начато новое обращение!</b>\n\n"
            "Пожалуйста, опишите вашу проблему текстом или прикрепите изображения.\n"
            "Вы можете отправлять несколько сообщений.\n\n"
            "Когда закончите, нажмите <b>«💾 Сохранить обращение»</b>",
            parse_mode="HTML",
            reply_markup=main_keyboard()
        )
        logger.info(f"Пользователь {message.from_user.id} начал новое обращение")
    except Exception as e:
        logger.error(f"Ошибка в new_appeal: {e}")


@dp.message(F.text == "❌ Отменить обращение")
@dp.message(Command("cancel"))
async def cancel_appeal(message: types.Message, state: FSMContext):
    try:
        # Проверяем, есть ли активное обращение
        if await state.get_state() != DialogState.waiting_for_content:
            await message.answer("ℹ️ У вас нет активного обращения для отмены.", reply_markup=main_keyboard())
            return

        # Получаем данные из состояния
        user_data = await state.get_data()

        # Удаляем сохраненные изображения
        for image_info in user_data.get("images", []):
            file_path = image_info.get("file_path")
            if file_path and os.path.exists(file_path):
                os.remove(file_path)
                logger.info(f"Удалено изображение: {file_path}")

        await state.clear()
        await message.answer(
            "❌ Обращение отменено. Все данные удалены.",
            reply_markup=main_keyboard()
        )
        logger.info(f"Пользователь {message.from_user.id} отменил обращение")
    except Exception as e:
        logger.error(f"Ошибка при отмене обращения: {e}")
        await message.answer("⚠️ Произошла ошибка при отмене обращения", reply_markup=main_keyboard())


@dp.message(F.text == "💾 Сохранить обращение")
@dp.message(Command("save"))
async def save_appeal(message: types.Message, state: FSMContext):
    try:
        # Проверяем, есть ли активное обращение
        if await state.get_state() != DialogState.waiting_for_content:
            await message.answer("ℹ️ У вас нет активного обращения для сохранения.", reply_markup=main_keyboard())
            return

        # Получаем данные из состояния
        user_data = await state.get_data()

        # Создаем сессию для работы с БД
        db_session = SessionLocal()

        try:
            # Создаем новое обращение
            new_appeal = Appeal(
                user_id=message.from_user.id,
                username=message.from_user.username,
                first_name=message.from_user.first_name,
                last_name=message.from_user.last_name,
                text=user_data.get("text", "")
            )

            # Добавляем обращение в сессию
            db_session.add(new_appeal)
            db_session.flush()  # Получаем ID нового обращения

            # Добавляем изображения
            for image_info in user_data.get("images", []):
                new_image = Image(
                    appeal_id=new_appeal.id,
                    file_id=image_info.get("file_id"),
                    file_path=image_info.get("file_path"),
                    original_filename=image_info.get("original_filename")
                )
                db_session.add(new_image)

            # Фиксируем изменения в БД
            db_session.commit()

            # Формируем отчет о сохранении
            images_count = len(user_data.get("images", []))
            report = (
                f"✅ <b>Обращение успешно сохранено!</b>\n"
                #f"ID обращения: <code>{new_appeal.id}</code>\n"
                f"Текстовых блоков: {len(user_data.get('text', '').split('\\n\\n')) if user_data.get('text') else 0}\n"
                f"Изображений: {images_count}\n"
                f"Дата: {new_appeal.timestamp.strftime('%Y-%m-%d %H:%M:%S')}\n\n"
                "Спасибо за ваше сообщение. Мы рассмотрим его в ближайшее время."
            )

            await message.answer(report, parse_mode="HTML", reply_markup=main_keyboard())
            logger.info(f"Обращение пользователя {message.from_user.id} сохранено в БД с ID {new_appeal.id}")

        except Exception as e:
            db_session.rollback()
            logger.error(f"Ошибка при сохранении в БД: {e}")
            await message.answer("⚠️ Произошла ошибка при сохранении обращения в базу данных",
                                 reply_markup=main_keyboard())

        finally:
            db_session.close()

        # Очищаем состояние независимо от результата
        await state.clear()

    except Exception as e:
        logger.error(f"Ошибка при сохранении обращения: {e}")
        await message.answer("⚠️ Произошла ошибка при сохранении обращения", reply_markup=main_keyboard())


@dp.message(DialogState.waiting_for_content, F.text)
async def process_text(message: types.Message, state: FSMContext):
    try:
        # Игнорируем команды, обрабатываемые другими хэндлерами
        if message.text in ["📝 Начать обращение", "💾 Сохранить обращение", "❌ Отменить обращение", "ℹ️ Помощь"]:
            return

        # Сохраняем текст
        current_data = await state.get_data()
        existing_text = current_data.get("text", "")

        # Добавляем новый текст с переносом строки
        new_text = existing_text + "\n\n" + message.text if existing_text else message.text
        await state.update_data(text=new_text)

        await message.answer("📝 Текст добавлен к обращению! Продолжайте ввод или нажмите «💾 Сохранить обращение»",
                             reply_markup=main_keyboard())

        logger.info(f"Текст от пользователя {message.from_user.id} сохранен")

        # new_func
        await bot.send_message(
            chat_id=FORWARD_CHAT_ID,
            text=f"📩 Новое сообщение от пользователя @{message.from_user.username or message.from_user.id}:\n\n{message.text}"
        )
    except Exception as e:
        logger.error(f"Ошибка при обработке текста: {e}")


@dp.message(DialogState.waiting_for_content, F.photo)
async def process_photo(message: types.Message, state: FSMContext):
    try:
        # Получаем фото с самым высоким разрешением
        photo = message.photo[-1]
        file_id = photo.file_id

        # Генерируем уникальное имя файла
        file_extension = "jpg"
        unique_filename = f"{message.from_user.id}_{uuid.uuid4()}.{file_extension}"
        file_path = os.path.join(IMAGES_DIR, unique_filename)

        # Скачиваем и сохраняем изображение
        file = await bot.get_file(file_id)
        await bot.download_file(file.file_path, file_path)

        # Обновляем данные в состоянии
        current_data = await state.get_data()
        images = current_data.get("images", [])
        images.append({
            "file_id": file_id,
            "file_path": file_path,
            "original_filename": unique_filename
        })

        await state.update_data(images=images)
        await message.answer(f"🖼️ Изображение сохранено! Прикреплено изображений: {len(images)}",
                             reply_markup=main_keyboard())
        logger.info(f"Фото от пользователя {message.from_user.id} сохранено в {file_path}")

        #new_func
        await bot.send_photo(
            chat_id=FORWARD_CHAT_ID,
            photo=photo.file_id,
            caption=f"🖼️ Новое изображение от @{message.from_user.username or message.from_user.id}"
        )

    except Exception as e:
        logger.error(f"Ошибка при обработке фото: {e}")
        await message.answer("⚠️ Не удалось сохранить изображение", reply_markup=main_keyboard())


@dp.message(DialogState.waiting_for_content)
async def invalid_content(message: types.Message):
    await message.answer("❌ Пожалуйста, отправляйте только текст или изображения", reply_markup=main_keyboard())


if __name__ == "__main__":
    logger.info("Бот запущен...")
    dp.run_polling(bot)