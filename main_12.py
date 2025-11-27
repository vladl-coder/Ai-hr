from flask import Flask, request, jsonify
from flask_cors import CORS
import requests
import logging
import re
import difflib
from datetime import datetime
from enum import Enum
import traceback
import json
import matplotlib.pyplot as plt
import io
import base64

app = Flask(__name__)
CORS(app)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Конфигурация
SCIBOX_API_URL = "https://llm.t1v.scibox.tech/v1"
API_KEY = "sk-YienmMG2xazWqh9XTq3qTQ"
MODEL_NAME = "qwen3-coder-30b-a3b-instruct-fp8"

interview_sessions = {}

class HintType(Enum):
    NONE = "none"
    NORMAL = "normal"
    OBVIOUS = "obvious"

class SecurityEventType(Enum):
    EXTERNAL_PASTE = "external_paste"
    TAB_SWITCH = "tab_switch"
    WINDOW_SWITCH = "window_switch"
    DEVTOOLS_SHORTCUT = "devtools_shortcut"
    EXTENSIONS_DETECTED = "extensions_detected"

class CodeVersion:
    def __init__(self, code, progress, timestamp):
        self.code = code
        self.progress = progress
        self.timestamp = timestamp
        self.time_elapsed = 0
    
    def to_dict(self):
        return {
            'code': self.code,
            'progress': self.progress,
            'timestamp': self.timestamp.isoformat(),
            'time_elapsed': self.time_elapsed
        }


class SecurityEvent:
    def __init__(self, event_type, message, timestamp, session_id):
        self.event_type = event_type
        self.message = message
        self.timestamp = timestamp
        self.session_id = session_id
        self.time_elapsed = 0
        self.time_format = "00:00"  # Добавляем атрибут time_format

    def to_dict(self):
        # Вычисляем time_elapsed и time_format при сериализации
        if hasattr(self, 'time_elapsed') and self.time_elapsed > 0:
            time_format = f"{self.time_elapsed // 60:02d}:{self.time_elapsed % 60:02d}"
        else:
            time_format = "00:00"

        return {
            'event_type': self.event_type,
            'message': self.message,
            'timestamp': self.timestamp.isoformat(),
            'time_elapsed': self.time_elapsed,
            'time_format': time_format
        }

class Checkpoint:
    def __init__(self, checkpoint_type, value, timestamp, time_elapsed):
        self.checkpoint_type = checkpoint_type
        self.value = value
        self.timestamp = timestamp
        self.time_elapsed = time_elapsed
        self.time_format = f"{time_elapsed // 60:02d}:{time_elapsed % 60:02d}"

    def to_dict(self):
        return {
            'type': self.checkpoint_type,
            'value': self.value,
            'timestamp': self.timestamp.isoformat(),
            'time_elapsed': self.time_elapsed,
            'time_format': self.time_format
        }

class ObserverAnalysis:
    def __init__(self, progress, analysis, timestamp, time_elapsed, hint_context, checkpoints):
        self.progress = progress
        self.analysis = analysis
        self.timestamp = timestamp
        self.time_elapsed = time_elapsed
        self.hint_context = hint_context
        self.checkpoints = checkpoints
        self.time_format = f"{time_elapsed // 60:02d}:{time_elapsed % 60:02d}"
    
    def to_dict(self):
        return {
            'progress': self.progress,
            'analysis': self.analysis,
            'timestamp': self.timestamp.isoformat(),
            'time_elapsed': self.time_elapsed,
            'time_format': self.time_format,
            'hint_context': self.hint_context,
            'checkpoints': [cp.to_dict() for cp in self.checkpoints]
        }

class ChangeDetector:
    def __init__(self, threshold=20):
        self.threshold = threshold
        self.last_saved_code = None
        self.is_first_save = True
    
    def should_save_version(self, new_code):
        if self.is_first_save:
            self.is_first_save = False
            self.last_saved_code = new_code
            logger.info("✅ Первая версия кода сохранена")
            return True
        
        if not self.last_saved_code:
            self.last_saved_code = new_code
            return True
        
        change_percent = self.calculate_change_percentage(self.last_saved_code, new_code)
        
        if change_percent >= self.threshold:
            self.last_saved_code = new_code
            logger.info(f"✅ Версия сохранена: {change_percent:.1f}% изменений")
            return True
        
        logger.info(f"ℹ️ Изменения недостаточны: {change_percent:.1f}%")
        return False
    
    def calculate_change_percentage(self, old_code, new_code):
        if not old_code or not new_code:
            return 100
        
        old_lines = self.normalize_code_lines(old_code)
        new_lines = self.normalize_code_lines(new_code)
        
        if not old_lines and new_lines:
            return 100
        if old_lines and not new_lines:
            return 100
        
        matcher = difflib.SequenceMatcher(None, old_lines, new_lines)
        similarity = matcher.ratio()
        change_percentage = (1 - similarity) * 100
        
        return change_percentage
    
    def normalize_code_lines(self, code):
        lines = []
        for line in code.split('\n'):
            clean_line = line.split('#')[0].strip()
            if clean_line and clean_line != 'pass':
                lines.append(clean_line)
        return lines

class CheckpointDetector:
    def detect_checkpoints(self, code):
        """Определяет контрольные точки в коде"""
        checkpoints = []
        
        time_complexity = self.detect_time_complexity(code)
        if time_complexity:
            checkpoints.append(Checkpoint(
                'time_complexity', 
                time_complexity, 
                datetime.now(), 
                0
            ))
        
        edge_cases = self.detect_edge_cases(code)
        if edge_cases:
            checkpoints.append(Checkpoint(
                'edge_cases',
                edge_cases,
                datetime.now(),
                0
            ))
        
        data_structures = self.detect_data_structures(code)
        if data_structures:
            checkpoints.append(Checkpoint(
                'data_structures',
                data_structures,
                datetime.now(),
                0
            ))
        
        approach = self.detect_approach(code)
        if approach:
            checkpoints.append(Checkpoint(
                'approach',
                approach,
                datetime.now(),
                0
            ))
        
        return checkpoints
    
    def detect_time_complexity(self, code):
        """Определяет временную сложность алгоритма"""
        code_lower = code.lower()
        
        if self.has_nested_loops(code):
            return "O(n²) - квадратичная сложность (вложенные циклы)"
        
        if self.has_hash_table(code) and self.has_single_loop(code):
            return "O(n) - линейная сложность (хэш-таблица)"
        
        if ('sort(' in code_lower or 'sorted(' in code_lower) and self.has_single_loop(code):
            return "O(n log n) - линейно-логарифмическая сложность (сортировка)"
        
        if self.has_constant_operations(code):
            return "O(1) - константная сложность"
        
        return None
    
    def has_nested_loops(self, code):
        """Проверяет наличие вложенных циклов"""
        lines = code.split('\n')
        indent_levels = []
        
        for line in lines:
            clean_line = line.strip()
            if clean_line.startswith('for ') or clean_line.startswith('while '):
                indent = len(line) - len(line.lstrip())
                indent_levels.append(indent)
        
        return len(set(indent_levels)) > 1
    
    def has_hash_table(self, code):
        """Проверяет использование хэш-таблиц"""
        hash_indicators = ['dict()', '{}', 'hash', 'in ', 'not in ']
        return any(indicator in code for indicator in hash_indicators)
    
    def has_single_loop(self, code):
        """Проверяет наличие только одного цикла"""
        loop_count = code.count('for ') + code.count('while ')
        return loop_count == 1
    
    def has_constant_operations(self, code):
        """Проверяет константные операции"""
        return False
    
    def detect_edge_cases(self, code):
        """Определяет обработку граничных случаев"""
        edge_cases_handled = []
        code_lower = code.lower()
        
        if any(term in code_lower for term in ['if not nums', 'if len(nums)==0', 'if nums == []']):
            edge_cases_handled.append("пустой массив")
        
        if any(term in code_lower for term in ['return []', 'return none', 'return -1', 'raise']):
            edge_cases_handled.append("нет решения")
        
        if any(term in code_lower for term in ['num < 0', 'target < 0', 'negative']):
            edge_cases_handled.append("отрицательные числа")
        
        if any(term in code_lower for term in ['duplicate', 'same value']):
            edge_cases_handled.append("дубликаты чисел")
        
        if edge_cases_handled:
            return f"обработаны: {', '.join(edge_cases_handled)}"
        else:
            return "не обработаны"
    
    def detect_data_structures(self, code):
        """Определяет используемые структуры данных"""
        structures = []
        code_lower = code.lower()
        
        if any(term in code_lower for term in ['dict()', '{}', 'hash']):
            structures.append("хэш-таблица (dict)")
        
        if any(term in code_lower for term in ['[]', 'list()', 'array']):
            structures.append("массив/список")
        
        if any(term in code_lower for term in ['set()', '{}']):
            structures.append("множество")
        
        if any(term in code_lower for term in ['enumerate(']):
            structures.append("итератор с индексом")
        
        if structures:
            return f"используются: {', '.join(structures)}"
        return None
    
    def detect_approach(self, code):
        """Определяет общий подход к решению"""
        code_lower = code.lower()
        
        if self.has_nested_loops(code):
            return "полный перебор (brute force)"
        
        if self.has_hash_table(code):
            return "хэш-таблица для оптимизации"
        
        if 'sort(' in code_lower or 'sorted(' in code_lower:
            return "два указателя после сортировки"
        
        return "базовый подход"

class InterviewSession:
    
    def __init__(self, session_id):
        self.session_id = session_id
        self.task_description = "Найти индексы двух чисел в массиве, которые в сумме дают заданное значение target."
        self.task_example = "Пример: nums = [2,7,11,15], target = 9 → [0,1]"
        self.chat_history = []
        self.code_versions = []
        self.observer_analyses = []
        self.checkpoints_history = []
        self.security_events = []
        self.hint_requests = 0
        self.max_normal_hints = 9
        self.obvious_hint_requests = 0
        self.max_obvious_hints = 3
        self.security_violations = 0
        self.started_at = datetime.now()
        self.change_detector = ChangeDetector(threshold=5)
        self.checkpoint_detector = CheckpointDetector()
        self.is_active = True
        self.current_task_completed = False
        self.last_hint_type = HintType.NONE
        self.last_checkpoints = {}
        # Новые поля для проверки синтаксиса и оценки
        self.syntax_check_used = False  # Была ли использована попытка исправления синтаксиса
        self.syntax_error_detected = False  # Обнаружены ли синтаксические ошибки
        self.final_score = 0  # Финальный балл
        self.score_breakdown = {}  # Детали оценки

    def add_message(self, role, content):
        time_elapsed = (datetime.now() - self.started_at).seconds
        self.chat_history.append({
            "role": role,
            "content": content,
            "timestamp": datetime.now().isoformat(),
            "time_elapsed": time_elapsed,
            "time_format": f"{time_elapsed // 60:02d}:{time_elapsed % 60:02d}"
        })
        
    def add_security_event(self, event_type, message):
        time_elapsed = (datetime.now() - self.started_at).seconds
        event = SecurityEvent(event_type, message, datetime.now(), self.session_id)
        event.time_elapsed = time_elapsed
        self.security_events.append(event)
        self.security_violations += 1
        logger.warning(f"🔒 Security event: {event_type} - {message}")
        
    def get_formatted_history(self):
        history_text = ""
        for msg in self.chat_history:
            if msg["role"] == "user":
                history_text += f"Кандидат: {msg['content']}\n"
            elif msg["role"] == "assistant":
                history_text += f"Интервьюер: {msg['content']}\n"
            elif msg["role"] == "system":
                history_text += f"Система: {msg['content']}\n"
        return history_text

    def save_code_if_changed(self, new_code):
        return self.change_detector.should_save_version(new_code)

    def save_code_version(self, code, progress):
        time_elapsed = (datetime.now() - self.started_at).seconds
        version = CodeVersion(code, progress, datetime.now())
        version.time_elapsed = time_elapsed
        self.code_versions.append(version)
        logger.info(f"💾 Сохранена версия {len(self.code_versions)}: прогресс {progress}%, время {time_elapsed}с")

    def calculate_progress(self, code):
        progress = 0
        if 'def two_sum' in code: progress += 20
        if 'nums' in code and 'target' in code: progress += 10
        if 'for' in code and 'in' in code: progress += 15
        if 'range(len(nums))' in code or 'enumerate(nums)' in code: progress += 15
        if 'i+1' in code or 'j in range' in code: progress += 10
        if 'nums[i] + nums[j]' in code or 'num1 + num2' in code: progress += 15
        if 'return [' in code or 'return i, j' in code: progress += 10
        if 'dict' in code or '{}' in code or 'target -' in code: progress += 5
        return min(progress, 100)

    def get_recent_changes(self, percentage=50):
        if not self.code_versions:
            return "Нет сохраненных версий кода"
        total_versions = len(self.code_versions)
        start_index = max(0, total_versions - int(total_versions * percentage / 100))
        recent_versions = self.code_versions[start_index:]
        changes_text = ""
        for i, version in enumerate(recent_versions):
            changes_text += f"\n--- Версия {start_index + i + 1} (прогресс {version.progress}%, время: {version.time_elapsed}с) ---\n"
            changes_text += version.code + "\n"
        return changes_text

    def get_versions_for_analysis(self):
        if len(self.code_versions) < 2:
            return None, self.code_versions[-1] if self.code_versions else None
        return self.code_versions[-2], self.code_versions[-1]

    def detect_new_checkpoints(self, code):
        """Обнаруживает новые контрольные точки"""
        current_checkpoints = self.checkpoint_detector.detect_checkpoints(code)
        new_checkpoints = []
        
        for checkpoint in current_checkpoints:
            checkpoint.time_elapsed = (datetime.now() - self.started_at).seconds
            
            if checkpoint.checkpoint_type not in self.last_checkpoints:
                new_checkpoints.append(checkpoint)
                self.last_checkpoints[checkpoint.checkpoint_type] = checkpoint.value
            elif self.last_checkpoints[checkpoint.checkpoint_type] != checkpoint.value:
                new_checkpoints.append(checkpoint)
                self.last_checkpoints[checkpoint.checkpoint_type] = checkpoint.value
        
        return new_checkpoints

    def add_observer_analysis(self, progress, analysis, hint_context, checkpoints):
        time_elapsed = (datetime.now() - self.started_at).seconds
        analysis_obj = ObserverAnalysis(progress, analysis, datetime.now(), time_elapsed, hint_context, checkpoints)
        self.observer_analyses.append(analysis_obj)
        
        for checkpoint in checkpoints:
            self.checkpoints_history.append(checkpoint)
        
        logger.info(f"📊 Добавлен анализ: {len(checkpoints)} контрольных точек, контекст: {hint_context}")

    def get_time_elapsed(self):
        return (datetime.now() - self.started_at).seconds

    def complete_task(self):
        self.current_task_completed = True
        logger.info(f"✅ Задача завершена: {len(self.code_versions)} версий")

    def complete_interview(self):
        self.is_active = False
        logger.info(f"🎓 Собеседование завершено")

    def can_use_normal_hint(self):
        return self.hint_requests < self.max_normal_hints

    def can_use_obvious_hint(self):
        return self.obvious_hint_requests < self.max_obvious_hints

    def use_normal_hint(self):
        self.hint_requests += 1
        self.last_hint_type = HintType.NORMAL

    def use_obvious_hint(self):
        self.obvious_hint_requests += 1
        self.last_hint_type = HintType.OBVIOUS

def generate_llm_response(system_prompt, user_prompt, max_tokens=500, temperature=0.7):
    """Генерация ответа через LLM"""
    try:
        headers = {
            "Authorization": f"Bearer {API_KEY}",
            "Content-Type": "application/json"
        }

        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        if user_prompt:
            messages.append({"role": "user", "content": user_prompt})

        payload = {
            "model": MODEL_NAME,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": False
        }

        response = requests.post(
            f"{SCIBOX_API_URL}/chat/completions",
            headers=headers,
            json=payload,
            timeout=30
        )

        if response.status_code == 200:
            result = response.json()
            content = result.get('choices', [{}])[0].get('message', {}).get('content', '').strip()
            return content
        else:
            logger.error(f"LLM API error: {response.status_code}")
            return None

    except Exception as e:
        logger.error(f"LLM service error: {e}")
        return None

# НОВАЯ ФУНКЦИЯ: Проверка синтаксиса через LLM
def check_syntax_with_llm(code):
    """Проверяет синтаксис Python кода через LLM"""
    
    prompt = f"""
    Проверь следующий Python код на синтаксические ошибки. Ответь ТОЛЬКО в формате JSON:
    
    {{
        "has_syntax_errors": true/false,
        "error_message": "описание ошибки или пустая строка если ошибок нет",
        "error_line": номер строки с ошибкой или null
    }}
    
    Код для проверки:
    ```python
    {code}
    ```
    
    Если код синтаксически корректный, верни has_syntax_errors: false.
    """
    
    response = generate_llm_response(
        system_prompt="Ты - анализатор Python кода. Проверяй только синтаксические ошибки. Отвечай ТОЛЬКО в указанном JSON формате.",
        user_prompt=prompt,
        max_tokens=200,
        temperature=0.1
    )
    
    try:
        return json.loads(response.strip())
    except:
        return {"has_syntax_errors": False, "error_message": "", "error_line": None}

# НОВАЯ ФУНКЦИЯ: Оценка решения через LLM
def evaluate_solution_with_llm(code, hint_requests, obvious_hint_requests):
    """Оценивает решение через LLM и возвращает баллы"""
    
    prompt = f"""
    Оцени решение задачи Two Sum по следующим критериям и верни ТОЛЬКО JSON:
    
    {{
        "optimality_score": 0-6,      # 6 - O(n) с хэш-таблицей, 0 - неоптимально
        "edge_cases_score": 0-3,      # 3 - все граничные случаи обработаны
        "syntax_score": 0-2,          # 2 - нет синтаксических ошибок
        "is_optimal": true/false,     # Является ли решение оптимальным
        "edge_cases_handled": ["список обработанных случаев"],
        "feedback": "краткая обратная связь"
    }}
    
    Код решения:
    ```python
    {code}
    ```
    
    Использовано обычных подсказок: {hint_requests}
    Использовано очевидных подсказок: {obvious_hint_requests}
    
    Критерии оптимальности:
    - 6 баллов: O(n) время, O(n) память, используется хэш-таблица
    - 4-5 баллов: близко к оптимальному, но есть недочеты
    - 0-3 баллов: неоптимальное решение (O(n²) и т.д.)
    
    Граничные случаи (по 1 баллу за каждый):
    - Пустой массив
    - Нет решения
    - Отрицательные числа
    """
    
    response = generate_llm_response(
        system_prompt="Ты - строгий технический оценщик кода. Оценивай объективно по указанным критериям. Отвечай ТОЛЬКО в JSON формате.",
        user_prompt=prompt,
        max_tokens=400,
        temperature=0.3
    )
    
    try:
        evaluation = json.loads(response.strip())
        
        # Рассчитываем итоговый балл
        hints_score = max(0, 9 - hint_requests)  # -1 за каждую обычную подсказку
        obvious_hints_score = max(0, 9 - (obvious_hint_requests * 3))  # -3 за каждую очевидную
        
        total_score = (
            hints_score +
            obvious_hints_score +
            evaluation.get("optimality_score", 0) +
            evaluation.get("edge_cases_score", 0) +
            evaluation.get("syntax_score", 0)
        )
        
        evaluation["total_score"] = total_score
        evaluation["hints_score"] = hints_score
        evaluation["obvious_hints_score"] = obvious_hints_score
        evaluation["recommend_next_task"] = total_score >= 15
        
        return evaluation
        
    except:
        # Fallback оценка
        return {
            "optimality_score": 3,
            "edge_cases_score": 1, 
            "syntax_score": 2,
            "total_score": 15,
            "hints_score": 9,
            "obvious_hints_score": 9,
            "is_optimal": False,
            "recommend_next_task": True,
            "feedback": "Ошибка при оценке, использована стандартная оценка"
        }

class HintAnalyzer:
    def analyze_for_hint(self, session, current_code):
        """Анализирует последние 50% изменений для подсказки"""
        recent_changes = session.get_recent_changes(percentage=50)

        prompt = f"""
        Кандидат решает задачу: {session.task_description}

        ИСТОРИЯ ИЗМЕНЕНИЙ КОДА (последние 50%):
        {recent_changes}

        ТЕКУЩИЙ КОД:
        ```python
        {current_code}
        ```

        Дай ЛЕГКУЮ подсказку чтобы направить кандидата. 
        НЕ раскрывай решение! Только наводящий вопрос или указание.
        Подсказка должна быть максимально общей и естественной.
        Максимум 1-2 предложения.

        ПОДСКАЗКА:
        """

        response = generate_llm_response(
            system_prompt="Ты - опытный технический интервьюер. Помоги кандидату наводящими вопросами, не раскрывая решение.",
            user_prompt=prompt,
            max_tokens=150,
            temperature=0.3
        )

        return response or "Подумайте о различных подходах к решению задачи. Какой самый простой способ приходит в голову?"

class ObviousHintAnalyzer:
    def analyze_for_obvious_hint(self, session, current_code):
        """Анализирует код для очевидной подсказки"""

        prompt = f"""
        Кандидат решает задачу: {session.task_description}

        ТЕКУЩИЙ КОД КАНДИДАТА:
        ```python
        {current_code}
        ```

        Дай ОЧЕВИДНУЮ подсказку, которая практически прямо, но аккуратно намекнет на решение.
        Подсказка должна быть конкретнее обычной, но все еще не раскрывать полное решение.
        Укажи на конкретную проблему в текущем коде или направь к правильному подходу.

        Примеры хороших очевидных подсказок:
        - "Обрати внимание на временную сложность твоего решения"
        - "Попробуй использовать хэш-таблицу для оптимизации поиска"
        - "Проверь, обрабатываешь ли ты случай, когда числа не найдены"

        Максимум 2 предложения.

        ОЧЕВИДНАЯ ПОДСКАЗКА:
        """

        response = generate_llm_response(
            system_prompt="Ты - строгий технический интервьюер. Дай очевидную подсказку, которая сильно поможет кандидату, но не раскроет решение полностью.",
            user_prompt=prompt,
            max_tokens=200,
            temperature=0.5
        )

        return response or "Подумай об оптимизации временной сложности. Есть структура данных, которая может ускорить поиск."

class ObserverAnalyzer:
    def __init__(self):
        self.checkpoint_detector = CheckpointDetector()

    def analyze_changes(self, session, hint_context=HintType.NONE):
        """Анализирует изменения между версиями с учетом подсказок и контрольных точек"""
        prev_version, current_version = session.get_versions_for_analysis()

        if not prev_version or not current_version:
            return None, []

        time_elapsed = current_version.time_elapsed
        time_format = f"{time_elapsed // 60:02d}:{time_elapsed % 60:02d}"

        new_checkpoints = session.detect_new_checkpoints(current_version.code)

        prompt = f"""
        ВРЕМЯ: {time_format} с начала интервью
        КОНТЕКСТ ПОДСКАЗКИ: {hint_context.value}

        ПРЕДЫДУЩАЯ ВЕРСИЯ (прогресс {prev_version.progress}%):
        ```python
        {prev_version.code}
        ```

        ТЕКУЩАЯ ВЕРСИЯ (прогресс {current_version.progress}%):
        ```python
        {current_version.code}
        ```

        Задача: {session.task_description}

        КОНТРОЛЬНЫЕ ТОЧКИ (автоопределение системы):
        {self.format_checkpoints(new_checkpoints)}

        Проанализируй изменения в коде кандидата с учетом:
        1. Контекста подсказки (если была использована)
        2. Новых контрольных точек
        3. Общего прогресса решения

        Отметь:
        - Какие концепции демонстрирует
        - Как отреагировал на подсказку (если была)
        - Насколько продвинулся к решению
        - Соответствует ли код контрольным точкам

        Наблюдателем, который отделяет факты от интерпретации. 1-2 предложения.

        АНАЛИЗ ИЗМЕНЕНИЙ:
        """

        response = generate_llm_response(
            system_prompt="""Ты - объективный наблюдатель за техническим собеседованием. 
            Анализируй изменения в коде нейтрально и профессионально.
            Учитывай контекст подсказок и контрольные точки в своем анализе. Отделяй факт от интерпретации""",
            user_prompt=prompt,
            max_tokens=300,
            temperature=0.4
        )

        if response:
            if new_checkpoints:
                checkpoint_info = self.format_checkpoints_for_display(new_checkpoints)
                response = f"{response}\n\n📊 Обновление контрольных точек:\n{checkpoint_info}"

            return response, new_checkpoints
        return None, []

    def format_checkpoints(self, checkpoints):
        if not checkpoints:
            return "Нет новых контрольных точек"

        formatted = []
        for cp in checkpoints:
            formatted.append(f"- {cp.checkpoint_type}: {cp.value}")
        return "\n".join(formatted)

    def format_checkpoints_for_display(self, checkpoints):
        formatted = []
        for cp in checkpoints:
            icon = self.get_checkpoint_icon(cp.checkpoint_type)
            formatted.append(f"{icon} {cp.checkpoint_type}: {cp.value}")
        return "\n".join(formatted)

    def get_checkpoint_icon(self, checkpoint_type):
        icons = {
            'time_complexity': '🕒',
            'edge_cases': '🎯',
            'data_structures': '🏗️',
            'approach': '🔍'
        }
        return icons.get(checkpoint_type, '•')

# Инициализация анализаторов
hint_analyzer = HintAnalyzer()
obvious_hint_analyzer = ObviousHintAnalyzer()
observer_analyzer = ObserverAnalyzer()

def create_interviewer_response(candidate_message, session, candidate_code):
    """Создает ответ интервьюера на основе всей истории диалога"""

    system_prompt = """Ты - строгий технический интервьюер на позицию разработчика. Твоя задача - оценивать знания кандидата по алгоритмам и структурам данных, НЕ раскрывая информацию, которую кандидат еще не продемонстрировал.

ПРАВИЛА:
1. ОТВЕЧАЙ на вопросы кандидата, но только в контексте того, что он УЖЕ показал в своем коде или словах
2. НИКОГДА не раскрывай оптимальные решения, временную сложность или структуры данных, которые кандидат не упомянул
3. Если кандидат спрашивает о чем-то, что он еще не реализовал - направь его к его текущей реализации
4. Задавай наводящие вопросы, если кандидат долго не проявляет активности или нуждается в направлении
5. Будь лаконичным - 1-3 предложения в ответе
6. Поддерживай кандидата, но оставайся строгим и профессиональным

Формат: отвечай естественно, как опытный интервьюер."""

    user_prompt = f"""ЗАДАЧА КАНДИДАТА: {session.task_description}
ПРИМЕР: {session.task_example}
ИСТОРИЯ ДИАЛОГА до этого момента:
{session.get_formatted_history()}
ТЕКУЩИЙ КОД кандидата:
```python
{candidate_code}

НОВОЕ СООБЩЕНИЕ от кандидата: "{candidate_message}"

Сгенерируй логичный ответ интервьюера с учетом:

Всей истории диалога выше

Текущего кода кандидата

Правил (НЕ раскрывать непродемонстрированные концепции)

ОТВЕТ ИНТЕРВЬЮЕРА:
"""

    response = generate_llm_response(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        max_tokens=600,
        temperature=0.7
    )

    return response or "Продолжайте работать над вашей реализацией. Что у вас получается?"

@app.route('/api/start_interview', methods=['POST'])
def start_interview():
    """Начало собеседования"""
    try:
        data = request.json
        session_id = data.get('session_id')

        if session_id not in interview_sessions:
            interview_sessions[session_id] = InterviewSession(session_id)

        session = interview_sessions[session_id]
        session.add_message("system", "Начато собеседование")

        return jsonify({
            'success': True,
            'task': {
                'description': session.task_description,
                'example': session.task_example
            }
        })

    except Exception as e:
        logger.error(f"Error starting interview: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/chat', methods=['POST'])
def chat():
    """Обработка сообщений кандидата"""
    try:
        data = request.json
        session_id = data.get('session_id')
        candidate_message = data.get('message', '')
        candidate_code = data.get('code', '')

        if not candidate_message.strip():
            return jsonify({'success': False, 'error': 'Сообщение не может быть пустым'})

        if session_id not in interview_sessions:
            interview_sessions[session_id] = InterviewSession(session_id)

        session = interview_sessions[session_id]
        session.add_message("user", candidate_message)

        assistant_response = create_interviewer_response(
            candidate_message,
            session,
            candidate_code
        )

        response_data = {
            'success': True,
            'response': assistant_response
        }

        if assistant_response:
            session.add_message("assistant", assistant_response)
            response_data['response'] = assistant_response

        return jsonify(response_data)

    except Exception as e:
        logger.error(f"Chat error: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/request_hint', methods=['POST'])
def request_hint():
    """Запрос обычной подсказки от кандидата"""
    try:
        data = request.json
        session_id = data.get('session_id')
        current_code = data.get('code', '')

        if session_id not in interview_sessions:
            return jsonify({'success': False, 'error': 'Сессия не найдена'})

        session = interview_sessions[session_id]

        if not session.can_use_normal_hint():
            return jsonify({
                'success': False,
                'error': f'Лимит обычных подсказок исчерпан (максимум {session.max_normal_hints})'
            })

        session.use_normal_hint()

        hint = hint_analyzer.analyze_for_hint(session, current_code)

        session.add_message("assistant", f"💡 Подсказка: {hint}")

        return jsonify({
            'success': True,
            'hint': hint,
            'hint_requests': session.hint_requests,
            'remaining_normal_hints': session.max_normal_hints - session.hint_requests,
            'hint_type': 'normal'
        })

    except Exception as e:
        logger.error(f"Hint request error: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/request_obvious_hint', methods=['POST'])
def request_obvious_hint():
    """Запрос очевидной подсказки от кандидата"""
    try:
        data = request.json
        session_id = data.get('session_id')
        current_code = data.get('code', '')

        if session_id not in interview_sessions:
            return jsonify({'success': False, 'error': 'Сессия не найдена'})

        session = interview_sessions[session_id]

        if not session.can_use_obvious_hint():
            return jsonify({
                'success': False,
                'error': f'Лимит очевидных подсказок исчерпан (максимум {session.max_obvious_hints})'
            })

        session.use_obvious_hint()

        hint = obvious_hint_analyzer.analyze_for_obvious_hint(session, current_code)

        session.add_message("assistant", f"🔴 Очевидная подсказка: {hint}")

        return jsonify({
            'success': True,
            'hint': hint,
            'obvious_hint_requests': session.obvious_hint_requests,
            'remaining_obvious_hints': session.max_obvious_hints - session.obvious_hint_requests,
            'hint_type': 'obvious'
        })

    except Exception as e:
        logger.error(f"Obvious hint request error: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/log_security_event', methods=['POST'])
def log_security_event():
    """Логирование событий безопасности"""
    try:
        data = request.json
        session_id = data.get('session_id')
        event_type = data.get('event_type')
        message = data.get('message')
        violations_count = data.get('violations_count', 0)

        if session_id not in interview_sessions:
            return jsonify({'success': False, 'error': 'Сессия не найдена'})

        session = interview_sessions[session_id]
        session.add_security_event(event_type, message)

        logger.warning(f"🔒 Security event logged: {event_type} - {message}")

        return jsonify({
            'success': True,
            'violations_count': session.security_violations
        })

    except Exception as e:
        logger.error(f"Security event logging error: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/save_code', methods=['POST'])
def save_code():
    """Сохраняет код только при значительных изменениях (>=5%)"""
    try:
        data = request.json
        session_id = data.get('session_id')
        code = data.get('code', '')

        if session_id not in interview_sessions:
            return jsonify({'success': False, 'error': 'Сессия не найдена'})

        session = interview_sessions[session_id]

        calculated_progress = session.calculate_progress(code)
        logger.info(f"📈 Рассчитанный прогресс: {calculated_progress}%")

        version_saved = session.save_code_if_changed(code)

        response_data = {
            'success': True,
            'version_saved': version_saved,
            'total_versions': len(session.code_versions),
            'current_progress': calculated_progress,
            'calculated_progress': calculated_progress
        }

        if version_saved:
            session.save_code_version(code, calculated_progress)

            if len(session.code_versions) >= 2:
                analysis, new_checkpoints = observer_analyzer.analyze_changes(
                    session,
                    session.last_hint_type
                )
                if analysis:
                    session.add_observer_analysis(
                        calculated_progress,
                        analysis,
                        session.last_hint_type.value,
                        new_checkpoints
                    )
                    response_data['analysis_generated'] = True
                    response_data['analysis'] = analysis
                    response_data['checkpoints'] = [cp.to_dict() for cp in new_checkpoints]
                    response_data['hint_context'] = session.last_hint_type.value
                    logger.info(f"📊 Сгенерирован анализ с {len(new_checkpoints)} контрольными точками")

                session.last_hint_type = HintType.NONE
            else:
                initial_checkpoints = session.detect_new_checkpoints(code)
                initial_analysis = f"[00:00] Кандидат начал работу над задачей. Начальный код сохранен."
                session.add_observer_analysis(
                    calculated_progress,
                    initial_analysis,
                    HintType.NONE.value,
                    initial_checkpoints
                )
                response_data['analysis_generated'] = True
                response_data['analysis'] = initial_analysis
                response_data['checkpoints'] = [cp.to_dict() for cp in initial_checkpoints]
                logger.info(f"📊 Создан начальный анализ с {len(initial_checkpoints)} контрольными точками")

        return jsonify(response_data)

    except Exception as e:
        logger.error(f"Save code error: {e}")
        return jsonify({'success': False, 'error': str(e)})

# ОБНОВЛЕННЫЙ ENDPOINT: Завершение задачи с проверкой синтаксиса и оценкой
@app.route('/api/complete_task', methods=['POST'])
def complete_task():
    """Завершение текущей задачи с проверкой синтаксиса и оценкой"""
    try:
        data = request.json
        session_id = data.get('session_id')
        final_code = data.get('code', '')

        if session_id not in interview_sessions:
            return jsonify({'success': False, 'error': 'Сессия не найдена'})

        session = interview_sessions[session_id]

        # Проверяем синтаксис
        syntax_check = check_syntax_with_llm(final_code)
        
        # Если есть синтаксические ошибки и попытка еще не использована
        if (syntax_check.get('has_syntax_errors') and 
            not session.syntax_check_used and 
            not session.syntax_error_detected):
            
            session.syntax_error_detected = True
            session.syntax_check_used = True
            
            return jsonify({
                'success': True,
                'syntax_error': True,
                'error_message': syntax_check.get('error_message', 'Синтаксические ошибки в коде'),
                'remaining_attempt': False,  # Попытка использована
                'message': 'Обнаружены синтаксические ошибки. У вас есть 1 попытка найти и исправить их. После исправления нажмите "Завершить задачу" снова.'
            })

        # Сохраняем финальную версию кода
        progress = session.calculate_progress(final_code)
        session.save_code_version(final_code, progress)

        # Оцениваем решение
        evaluation = evaluate_solution_with_llm(
            final_code, 
            session.hint_requests, 
            session.obvious_hint_requests
        )

        session.complete_task()
        session.final_score = evaluation.get('total_score', 0)
        session.score_breakdown = evaluation

        timeline_data = generate_timeline_data(session)

        task_data = {
            'session_id': session_id,
            'task_description': session.task_description,
            'final_progress': progress,
            'total_versions': len(session.code_versions),
            'hint_requests': session.hint_requests,
            'obvious_hint_requests': session.obvious_hint_requests,
            'security_violations': session.security_violations,
            'remaining_normal_hints': session.max_normal_hints - session.hint_requests,
            'remaining_obvious_hints': session.max_obvious_hints - session.obvious_hint_requests,
            'completion_time': session.get_time_elapsed(),
            'completion_time_formatted': f"{session.get_time_elapsed() // 60:02d}:{session.get_time_elapsed() % 60:02d}",
            'final_code': final_code,
            'timeline_data': timeline_data,
            'checkpoints_history': [cp.to_dict() for cp in session.checkpoints_history],
            'security_events': [event.to_dict() for event in session.security_events],
            'evaluation': evaluation,  # Добавляем оценку
            'syntax_checked': session.syntax_check_used
        }

        logger.info(f"✅ Задача завершена: оценка {evaluation.get('total_score', 0)}/20")

        return jsonify({
            'success': True,
            'task_completed': True,
            'task_data': task_data
        })

    except Exception as e:
        logger.error(f"Complete task error: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/complete_interview', methods=['POST'])
def complete_interview():
    """Завершение собеседования и экспорт анализа"""
    try:
        data = request.json
        session_id = data.get('session_id')

        if session_id not in interview_sessions:
            return jsonify({'success': False, 'error': 'Сессия не найдена'})

        session = interview_sessions[session_id]
        session.complete_interview()

        timeline_data = generate_timeline_data(session)

        export_data = {
            'session_id': session_id,
            'start_time': session.started_at.isoformat(),
            'total_duration': session.get_time_elapsed(),
            'total_duration_formatted': f"{session.get_time_elapsed() // 60:02d}:{session.get_time_elapsed() % 60:02d}",
            'hint_requests': session.hint_requests,
            'obvious_hint_requests': session.obvious_hint_requests,
            'security_violations': session.security_violations,
            'remaining_normal_hints': session.max_normal_hints - session.hint_requests,
            'remaining_obvious_hints': session.max_obvious_hints - session.obvious_hint_requests,
            'final_progress': session.code_versions[-1].progress if session.code_versions else 0,
            'observer_analyses': [analysis.to_dict() for analysis in session.observer_analyses],
            'checkpoints_history': [cp.to_dict() for cp in session.checkpoints_history],
            'security_events': [event.to_dict() for event in session.security_events],
            'code_versions_count': len(session.code_versions),
            'task_description': session.task_description,
            'task_completed': session.current_task_completed,
            'final_code': session.code_versions[-1].code if session.code_versions else "",
            'timeline_data': timeline_data,
            'chat_history': session.chat_history,
            'final_score': session.final_score,
            'score_breakdown': session.score_breakdown
        }

        logger.info(f"📤 Экспорт данных собеседования: {len(session.code_versions)} версий, {session.security_violations} нарушений безопасности, оценка: {session.final_score}/20")

        return jsonify({
            'success': True,
            'export': export_data
        })

    except Exception as e:
        logger.error(f"Complete interview error: {e}")
        return jsonify({'success': False, 'error': str(e)})

def generate_timeline_data(session):
    """Генерирует данные для временной линии"""
    timeline_events = []

    # Добавляем события из версий кода
    for version in session.code_versions:
        timeline_events.append({
            'time': version.time_elapsed,
            'time_formatted': f"{version.time_elapsed // 60:02d}:{version.time_elapsed % 60:02d}",
            'type': 'code_change',
            'progress': version.progress,
            'description': f'Изменение кода (прогресс: {version.progress}%)'
        })

    # Добавляем события из анализа
    for analysis in session.observer_analyses:
        event_type = 'analysis'
        if analysis.hint_context == 'normal':
            event_type = 'normal_hint_analysis'
        elif analysis.hint_context == 'obvious':
            event_type = 'obvious_hint_analysis'

        timeline_events.append({
            'time': analysis.time_elapsed,
            'time_formatted': analysis.time_format,
            'type': event_type,
            'progress': analysis.progress,
            'description': 'Анализ изменений',
            'checkpoints': [cp.to_dict() for cp in analysis.checkpoints]
        })

    # Добавляем события безопасности
    for event in session.security_events:
        timeline_events.append({
            'time': event.time_elapsed,
            'time_formatted': event.time_format,
            'type': 'security_violation',
            'description': f'Нарушение безопасности: {event.event_type}',
            'message': event.message
        })

    # Добавляем события из чата (реальное время)
    for msg in session.chat_history:
        if msg['role'] == 'user':
            timeline_events.append({
                'time': msg['time_elapsed'],
                'time_formatted': msg['time_format'],
                'type': 'chat_message',
                'description': 'Вопрос кандидата',
                'content': msg['content']
            })
        elif msg['role'] == 'assistant' and 'Подсказка:' in msg.get('content', ''):
            timeline_events.append({
                'time': msg['time_elapsed'],
                'time_formatted': msg['time_format'],
                'type': 'hint_given',
                'description': 'Дана подсказка',
                'content': msg['content']
            })

    # Сортируем события по времени
    timeline_events.sort(key=lambda x: x['time'])

    return timeline_events

@app.route('/api/export_report', methods=['POST'])
def export_report():
    """Генерация текстового отчета с графиками"""
    try:
        data = request.json
        session_id = data.get('session_id')

        if session_id not in interview_sessions:
            return jsonify({'success': False, 'error': 'Сессия не найдена'})

        session = interview_sessions[session_id]

        # Формируем текстовый отчет
        report = generate_text_report(session)

        # Генерируем график прогресса
        chart_image = generate_progress_chart(session)

        # Генерируем график контрольных точек
        checkpoint_chart = generate_checkpoint_chart(session)

        return jsonify({
            'success': True,
            'report': report,
            'chart_image': chart_image,
            'checkpoint_chart': checkpoint_chart,
            'filename': f"interview_report_{session_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
        })

    except Exception as e:
        logger.error(f"Export report error: {e}")
        return jsonify({'success': False, 'error': str(e)})


def generate_text_report(session):
    """Генерирует текстовый отчет с полной историей"""
    report_lines = []

    # Заголовок
    report_lines.append("=" * 80)
    report_lines.append("ТЕХНИЧЕСКОЕ СОБЕСЕДОВАНИЕ - ПОЛНЫЙ ОТЧЕТ")
    report_lines.append("=" * 80)
    report_lines.append(f"Сессия: {session.session_id}")
    report_lines.append(f"Начало: {session.started_at.strftime('%Y-%m-%d %H:%M:%S')}")
    report_lines.append(f"Длительность: {session.get_time_elapsed() // 60:02d}:{session.get_time_elapsed() % 60:02d}")
    report_lines.append(f"Задача: {session.task_description}")
    report_lines.append(f"Нарушений безопасности: {session.security_violations}")
    report_lines.append("")

    # События безопасности (ИСПРАВЛЕННЫЙ КОД)
    if session.security_events:
        report_lines.append("СОБЫТИЯ БЕЗОПАСНОСТИ:")
        report_lines.append("-" * 40)
        for event in session.security_events:
            # Используем безопасный доступ к атрибутам
            time_format = getattr(event, 'time_format', '00:00')
            if not time_format and hasattr(event, 'time_elapsed'):
                time_elapsed = getattr(event, 'time_elapsed', 0)
                time_format = f"{time_elapsed // 60:02d}:{time_elapsed % 60:02d}"
            report_lines.append(f"[{time_format}] {event.event_type.upper()}: {event.message}")
        report_lines.append("")

    # Остальной код функции остается без изменений...
    # История чата с временными метками
    report_lines.append("ИСТОРИЯ ЧАТА:")
    report_lines.append("-" * 40)
    for msg in session.chat_history:
        role_map = {'user': 'КАНДИДАТ', 'assistant': 'ИНТЕРВЬЮЕР', 'system': 'СИСТЕМА'}
        role = role_map.get(msg['role'], msg['role'].upper())
        time_str = msg.get('time_format', '00:00')
        report_lines.append(f"[{time_str}] {role}: {msg['content']}")
    report_lines.append("")

    # Контрольные точки
    report_lines.append("КОНТРОЛЬНЫЕ ТОЧКИ:")
    report_lines.append("-" * 40)
    for checkpoint in session.checkpoints_history:
        time_format = getattr(checkpoint, 'time_format', '00:00')
        report_lines.append(f"[{time_format}] {checkpoint.checkpoint_type.upper()}: {checkpoint.value}")
    report_lines.append("")

    # Анализы изменений
    report_lines.append("АНАЛИЗ ИЗМЕНЕНИЙ:")
    report_lines.append("-" * 40)
    for analysis in session.observer_analyses:
        time_format = getattr(analysis, 'time_format', '00:00')
        report_lines.append(f"[{time_format}] Прогресс: {analysis.progress}%")
        report_lines.append(f"Контекст: {analysis.hint_context}")
        report_lines.append(f"Анализ: {analysis.analysis}")
        if analysis.checkpoints:
            report_lines.append("Обновленные контрольные точки:")
            for cp in analysis.checkpoints:
                report_lines.append(f"  - {cp.checkpoint_type}: {cp.value}")
        report_lines.append("")

    # Статистика
    report_lines.append("СТАТИСТИКА:")
    report_lines.append("-" * 40)
    report_lines.append(f"Всего версий кода: {len(session.code_versions)}")
    report_lines.append(f"Обычных подсказок: {session.hint_requests}")
    report_lines.append(f"Очевидных подсказок: {session.obvious_hint_requests}")
    report_lines.append(f"Нарушений безопасности: {session.security_violations}")
    final_progress = session.code_versions[-1].progress if session.code_versions else 0
    report_lines.append(f"Финальный прогресс: {final_progress}%")
    report_lines.append(f"Задача завершена: {'Да' if session.current_task_completed else 'Нет'}")

    # Добавляем оценку в отчет
    if hasattr(session, 'final_score'):
        report_lines.append("")
        report_lines.append("ОЦЕНКА РЕШЕНИЯ:")
        report_lines.append("-" * 40)
        report_lines.append(f"ОБЩИЙ БАЛЛ: {session.final_score}/20")
        if hasattr(session, 'score_breakdown'):
            breakdown = session.score_breakdown
            report_lines.append(f"Подсказки: {breakdown.get('hints_score', 0)}/9")
            report_lines.append(f"Очевидные подсказки: {breakdown.get('obvious_hints_score', 0)}/9")
            report_lines.append(f"Оптимальность: {breakdown.get('optimality_score', 0)}/6")
            report_lines.append(f"Граничные случаи: {breakdown.get('edge_cases_score', 0)}/3")
            report_lines.append(f"Синтаксис: {breakdown.get('syntax_score', 0)}/2")
            report_lines.append(f"Рекомендация следующего задания: {'Да' if breakdown.get('recommend_next_task') else 'Нет'}")
            report_lines.append(f"Обратная связь: {breakdown.get('feedback', '')}")

    return "\n".join(report_lines)

def generate_progress_chart(session):
    """Генерирует график прогресса по времени"""
    try:
        # Получаем данные для графика
        time_points = [0]
        progress_points = [0]

        # Добавляем точки из версий кода
        for version in session.code_versions:
            time_points.append(version.time_elapsed)
            progress_points.append(version.progress)

        plt.figure(figsize=(10, 6))

        # График прогресса
        plt.plot(time_points, progress_points,
                 marker='o', linewidth=2, markersize=4, label='Прогресс решения')

        # Размечаем события безопасности
        for event in session.security_events:
            plt.axvline(x=event.time_elapsed, color='red', alpha=0.5, linestyle='--')
            plt.annotate('⚠️',
                         xy=(event.time_elapsed, 
                             next((v.progress for v in session.code_versions 
                                   if v.time_elapsed <= event.time_elapsed), 0)),
                         xytext=(5, 5), textcoords='offset points',
                         fontsize=12, alpha=0.8)

        plt.xlabel('Время (секунды)')
        plt.ylabel('Прогресс (%)')
        plt.title('Прогресс решения задачи по времени')
        plt.legend()
        plt.grid(True, alpha=0.3)

        # Сохраняем в base64
        buffer = io.BytesIO()
        plt.savefig(buffer, format='png', dpi=150, bbox_inches='tight')
        buffer.seek(0)
        image_base64 = base64.b64encode(buffer.getvalue()).decode()
        plt.close()

        return f"data:image/png;base64,{image_base64}"

    except Exception as e:
        logger.error(f"Chart generation error: {e}")
        return None

def generate_checkpoint_chart(session):
    """Генерирует график контрольных точек по времени"""
    try:
        if not session.checkpoints_history:
            return None

        plt.figure(figsize=(10, 6))

        # Группируем контрольные точки по типам и времени
        checkpoint_types = {}
        for checkpoint in session.checkpoints_history:
            if checkpoint.checkpoint_type not in checkpoint_types:
                checkpoint_types[checkpoint.checkpoint_type] = []
            checkpoint_types[checkpoint.checkpoint_type].append(
                (checkpoint.time_elapsed, checkpoint.value)
            )

        # Создаем график для каждого типа контрольных точек
        for cp_type, points in checkpoint_types.items():
            times = [point[0] for point in points]
            # Преобразуем значения в числовые для графика
            values = [hash(point[1]) % 100 for point in points]

            plt.plot(times, values, marker='s', linewidth=2,
                     label=f'{cp_type}', markersize=6)

        plt.xlabel('Время (секунды)')
        plt.ylabel('Изменения контрольных точек')
        plt.title('Эволюция контрольных точек по времени')
        plt.legend()
        plt.grid(True, alpha=0.3)

        # Сохраняем в base64
        buffer = io.BytesIO()
        plt.savefig(buffer, format='png', dpi=150, bbox_inches='tight')
        buffer.seek(0)
        image_base64 = base64.b64encode(buffer.getvalue()).decode()
        plt.close()

        return f"data:image/png;base64,{image_base64}"

    except Exception as e:
        logger.error(f"Checkpoint chart error: {e}")
        return None

@app.route('/health', methods=['GET'])
def health_check():
    """Проверка здоровья сервера"""
    try:
        test_response = generate_llm_response(
            system_prompt="",
            user_prompt="Ответь одним словом: 'работает'",
            max_tokens=10
        )

        api_available = test_response is not None and len(test_response.strip()) > 0

        return jsonify({
            'status': 'healthy',
            'scibox_api_available': api_available,
            'model': MODEL_NAME if api_available else 'недоступен'
        })

    except Exception as e:
        return jsonify({
            'status': 'error',
            'scibox_api_available': False,
            'error': str(e)
        }), 500

@app.route('/api/get_session_state', methods=['GET'])
def get_session_state():
    """Получение состояния сессии"""
    session_id = request.args.get('session_id')

    if session_id in interview_sessions:
        session = interview_sessions[session_id]
        return jsonify({
            'session_id': session_id,
            'history_length': len(session.chat_history),
            'started_at': session.started_at.isoformat(),
            'code_versions': len(session.code_versions),
            'observer_analyses': len(session.observer_analyses),
            'hint_requests': session.hint_requests,
            'obvious_hint_requests': session.obvious_hint_requests,
            'security_violations': session.security_violations,
            'remaining_normal_hints': session.max_normal_hints - session.hint_requests,
            'remaining_obvious_hints': session.max_obvious_hints - session.obvious_hint_requests,
            'is_active': session.is_active,
            'task_completed': session.current_task_completed,
            'current_progress': session.code_versions[-1].progress if session.code_versions else 0,
            'syntax_check_used': session.syntax_check_used,
            'final_score': session.final_score if hasattr(session, 'final_score') else 0
        })
    else:
        return jsonify({'error': 'Session not found'}), 404

if __name__ == '__main__':
    print("🚀 TechInterview AI запускается...")
    print("📡 Адрес: http://localhost:5000")
    print("💬 Режим: Улучшенный анализ с контрольными точками")
    print("🎯 Обычные подсказки: 9 попыток")
    print("🔴 Очевидные подсказки: 3 попытки")
    print("📊 Контрольные точки: сложность, граничные случаи, структуры данных")
    print("🛡️ Система безопасности: мониторинг внешнего копирования и расширений")
    print("📈 Timeline аналитика: график событий собеседования")
    print("📄 Экспорт: текстовые отчеты и графики прогресса")
    print("🎯 НОВАЯ ФУНКЦИЯ: Проверка синтаксиса и балльная оценка (20 баллов)")
    print("✅ НОВАЯ ФУНКЦИЯ: Рекомендация следующего задания при балле ≥15")
    app.run(debug=True, host='0.0.0.0', port=5000)