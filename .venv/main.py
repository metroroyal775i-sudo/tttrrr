import asyncio
import logging
import aiosqlite
from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import CommandStart, Command
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

# ================= КОНФИГУРАЦИЯ =================
BOT_TOKEN = "9164217776:AAGWSgUzNrW6Z8ylfZ9voJ4ID3-QMOEEcAs"
ADMIN_IDS = [5522198518]  # Замените на ваш Telegram ID
DB_PATH = "lucy_market.db"
SHOP_NAME = "Lucy Market"

logging.basicConfig(level=logging.INFO)
router = Router()


# ================= МАШИНА СОСТОЯНИЙ (FSM) =================
class AdminAddProduct(StatesGroup):
    waiting_for_name = State()
    waiting_for_desc = State()
    waiting_for_price = State()
    waiting_for_content = State()


class TopUpState(StatesGroup):
    waiting_for_amount = State()


# ================= БАЗА ДАННЫХ =================
async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                balance REAL DEFAULT 0.0
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT,
                price REAL NOT NULL,
                content TEXT NOT NULL,
                is_sold INTEGER DEFAULT 0
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                product_name TEXT,
                price REAL,
                content TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await db.commit()


async def get_or_create_user(user_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,))
        row = await cursor.fetchone()
        if row is None:
            await db.execute("INSERT INTO users (user_id, balance) VALUES (?, 0.0)", (user_id,))
            await db.commit()
            return 0.0
        return row[0]


# ================= КЛАВИАТУРЫ =================
def main_menu_kb(user_id: int) -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(text="🛍 Каталог товаров", callback_data="catalog")],
        [
            InlineKeyboardButton(text="👤 Профиль", callback_data="profile"),
            InlineKeyboardButton(text="💳 Пополнить ебааааланс", callback_data="topup"),
        ],
        [InlineKeyboardButton(text="📦 Мои покупки", callback_data="my_orders")],
    ]
    if user_id in ADMIN_IDS:
        buttons.append([InlineKeyboardButton(text="⚙️ Админ-панель", callback_data="admin_panel")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def back_to_main_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🔙 В главное меню", callback_data="main_menu")]]
    )


# ================= ОБРАБОТЧИКИ ПОЛЬЗОВАТЕЛЯ =================
@router.message(CommandStart())
async def cmd_start(message: Message):
    await get_or_create_user(message.from_user.id)
    await message.answer(
        f"👋 Добро пожаловать в <b>{SHOP_NAME}</b>!\n\n"
        "Здесь вы можете мгновенно приобрести цифровые товары, подписки и ключи.\n"
        "Выберите нужный раздел в меню ниже:",
        reply_markup=main_menu_kb(message.from_user.id),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "main_menu")
async def cb_main_menu(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text(
        f"🏠 <b>Главное меню {SHOP_NAME}</b>\nВыберите действие:",
        reply_markup=main_menu_kb(callback.from_user.id),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "profile")
async def cb_profile(callback: CallbackQuery):
    balance = await get_or_create_user(callback.from_user.id)
    await callback.message.edit_text(
        f"👤 <b>Ваш профиль</b>\n\n"
        f"🆔 ID: <code>{callback.from_user.id}</code>\n"
        f"💰 Баланс: <b>{balance:.2f} ₽</b>",
        reply_markup=back_to_main_kb(),
        parse_mode="HTML",
    )


# --- Пополнение баланса (Заглушка для теста + место под платежку) ---
@router.callback_query(F.data == "topup")
async def cb_topup(callback: CallbackQuery, state: FSMContext):
    await state.set_state(TopUpState.waiting_for_amount)
    await callback.message.edit_text(
        "💳 <b>Пополнение баланса</b>\n\n"
        "Введите сумму пополнения в рублях (например, <code>500</code>):\n"
        "<i>(В демо-режиме баланс зачисляется мгновенно без реальной оплаты)</i>",
        reply_markup=back_to_main_kb(),
        parse_mode="HTML",
    )


@router.message(TopUpState.waiting_for_amount)
async def process_topup(message: Message, state: FSMContext):
    try:
        amount = float(message.text.replace(",", "."))
        if amount <= 0:
            raise ValueError
    except ValueError:
        await message.answer("❌ Введите корректное положительное число.")
        return

    # ЗДЕСЬ ПОДКЛЮЧАЕТСЯ ПЛАТЕЖНЫЙ ШЛЮЗ (CryptoBot, ЮKassa, Lava, Telegram Stars и др.)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE users SET balance = balance + ? WHERE user_id = ?",
            (amount, message.from_user.id),
        )
        await db.commit()

    await state.clear()
    await message.answer(
        f"✅ Баланс успешно пополнен на <b>{amount:.2f} ₽</b>!",
        reply_markup=main_menu_kb(message.from_user.id),
        parse_mode="HTML",
    )


# --- Каталог и покупка ---
@router.callback_query(F.data == "catalog")
async def cb_catalog(callback: CallbackQuery):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT id, name, price FROM products WHERE is_sold = 0"
        )
        products = await cursor.fetchall()

    if not products:
        await callback.message.edit_text(
            "😔 В данный момент все товары раскуплены. Загляните позже!",
            reply_markup=back_to_main_kb(),
        )
        return

    buttons = [
        [InlineKeyboardButton(text=f"{name} — {price:.0f} ₽", callback_data=f"item_{prod_id}")]
        for prod_id, name, price in products
    ]
    buttons.append([InlineKeyboardButton(text="🔙 В главное меню", callback_data="main_menu")])

    await callback.message.edit_text(
        "🛍 <b>Доступные товары:</b>\nВыберите позицию для просмотра описания и покупки:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("item_"))
async def cb_item_detail(callback: CallbackQuery):
    prod_id = int(callback.data.split("_")[1])
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT name, description, price, is_sold FROM products WHERE id = ?",
            (prod_id,),
        )
        product = await cursor.fetchone()

    if not product or product[3] == 1:
        await callback.answer("❌ Товар уже куплен или удален.", show_alert=True)
        await cb_catalog(callback)
        return

    name, desc, price, _ = product
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"✅ Купить за {price:.2f} ₽", callback_data=f"buy_{prod_id}")],
            [InlineKeyboardButton(text="🔙 Назад в каталог", callback_data="catalog")],
        ]
    )
    await callback.message.edit_text(
        f"📦 <b>{name}</b>\n\n"
        f"📝 <b>Описание:</b>\n{desc}\n\n"
        f"💵 <b>Цена:</b> {price:.2f} ₽",
        reply_markup=kb,
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("buy_"))
async def cb_buy_item(callback: CallbackQuery):
    prod_id = int(callback.data.split("_")[1])
    user_id = callback.from_user.id

    async with aiosqlite.connect(DB_PATH) as db:
        # Проверяем баланс
        cur_user = await db.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,))
        balance = (await cur_user.fetchone())[0]

        # Проверяем товар
        cur_prod = await db.execute(
            "SELECT name, price, content, is_sold FROM products WHERE id = ?",
            (prod_id,),
        )
        product = await cur_prod.fetchone()

        if not product or product[3] == 1:
            await callback.answer("❌ Товар уже недоступен!", show_alert=True)
            return

        name, price, content, _ = product

        if balance < price:
            await callback.answer(
                f"❌ Недостаточно средств! Не хватает {price - balance:.2f} ₽",
                show_alert=True,
            )
            return

        # Списываем баланс, помечаем товар проданным, записываем заказ
        await db.execute("UPDATE users SET balance = balance - ? WHERE user_id = ?", (price, user_id))
        await db.execute("UPDATE products SET is_sold = 1 WHERE id = ?", (prod_id,))
        await db.execute(
            "INSERT INTO orders (user_id, product_name, price, content) VALUES (?, ?, ?, ?)",
            (user_id, name, price, content),
        )
        await db.commit()

    await callback.message.edit_text(
        f"🎉 <b>Спасибо за покупку!</b>\n\n"
        f"📦 Товар: <b>{name}</b>\n"
        f"🔑 Ваши данные / ключ:\n<code>{content}</code>\n\n"
        f"<i>Товар также сохранен в разделе «Мои покупки».</i>",
        reply_markup=back_to_main_kb(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "my_orders")
async def cb_my_orders(callback: CallbackQuery):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT product_name, price, content, created_at FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT 10",
            (callback.from_user.id,),
        )
        orders = await cursor.fetchall()

    if not orders:
        await callback.message.edit_text(
            "📭 У вас пока нет покупок.",
            reply_markup=back_to_main_kb(),
        )
        return

    text = "📦 <b>Ваши последние покупки:</b>\n\n"
    for name, price, content, date in orders:
        text += f"• <b>{name}</b> ({price:.0f} ₽) — {date[:10]}\n  Данные: <code>{content}</code>\n\n"

    await callback.message.edit_text(text, reply_markup=back_to_main_kb(), parse_mode="HTML")


# ================= АДМИН-ПАНЕЛЬ =================
@router.callback_query(F.data == "admin_panel")
async def cb_admin_panel(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="➕ Добавить товар", callback_data="admin_add_prod")],
            [InlineKeyboardButton(text="🔙 В главное меню", callback_data="main_menu")],
        ]
    )
    await callback.message.edit_text("⚙️ <b>Панель администратора</b>", reply_markup=kb, parse_mode="HTML")


@router.callback_query(F.data == "admin_add_prod")
async def cb_admin_add_prod(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    await state.set_state(AdminAddProduct.waiting_for_name)
    await callback.message.edit_text("1️⃣ Введите <b>название</b> товара (например, <code>Telegram Premium 1 мес</code>):", parse_mode="HTML")


@router.message(AdminAddProduct.waiting_for_name)
async def admin_prod_name(message: Message, state: FSMContext):
    await state.update_data(name=message.text)
    await state.set_state(AdminAddProduct.waiting_for_desc)
    await message.answer("2️⃣ Введите <b>описание</b> товара:", parse_mode="HTML")


@router.message(AdminAddProduct.waiting_for_desc)
async def admin_prod_desc(message: Message, state: FSMContext):
    await state.update_data(description=message.text)
    await state.set_state(AdminAddProduct.waiting_for_price)
    await message.answer("3️⃣ Введите <b>цену</b> товара в рублях (только число):", parse_mode="HTML")


@router.message(AdminAddProduct.waiting_for_price)
async def admin_prod_price(message: Message, state: FSMContext):
    try:
        price = float(message.text.replace(",", "."))
    except ValueError:
        await message.answer("❌ Введите число.")
        return
    await state.update_data(price=price)
    await state.set_state(AdminAddProduct.waiting_for_content)
    await message.answer(
        "4️⃣ Отправьте <b>сам цифровой товар</b> (ключ, логин:пароль, ссылку или инструкцию), "
        "который бот выдаст покупателю сразу после оплаты:",
        parse_mode="HTML",
    )


@router.message(AdminAddProduct.waiting_for_content)
async def admin_prod_content(message: Message, state: FSMContext):
    data = await state.get_data()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO products (name, description, price, content) VALUES (?, ?, ?, ?)",
            (data["name"], data["description"], data["price"], message.text),
        )
        await db.commit()

    await state.clear()
    await message.answer(
        f"✅ Товар <b>{data['name']}</b> успешно добавлен в каталог!",
        reply_markup=main_menu_kb(message.from_user.id),
        parse_mode="HTML",
    )


# ================= ЗАПУСК =================
async def main():
    await init_db()
    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher()
    dp.include_router(router)
    print(f"Бот {SHOP_NAME} запущен...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())

