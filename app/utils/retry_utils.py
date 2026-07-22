import time
import functools
from typing import Callable, Any, TypeVar, Optional
from loguru import logger

T = TypeVar('T')


def retry_with_backoff(
    max_attempts: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 30.0,
    exponential_base: float = 2.0,
    retryable_exceptions: tuple = (Exception,),
    on_retry: Optional[Callable] = None
):
    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @functools.wraps(func)
        def wrapper(*args, **kwargs) -> T:
            last_exception = None
            
            for attempt in range(1, max_attempts + 1):
                try:
                    if attempt > 1:
                        delay = min(base_delay * (exponential_base ** (attempt - 1)), max_delay)
                        logger.warning(f"重试 {func.__name__} (第{attempt}/{max_attempts}次), 等待{delay:.1f}s...")
                        time.sleep(delay)
                        
                        if on_retry:
                            on_retry(attempt, max_attempts, last_exception)
                    
                    result = func(*args, **kwargs)
                    
                    if attempt > 1:
                        logger.info(f"✅ {func.__name__} 在第{attempt}次尝试成功")
                    
                    return result
                    
                except retryable_exceptions as e:
                    last_exception = e
                    logger.warning(f"{func.__name__} 第{attempt}次失败: {str(e)}")
                    
                    if attempt == max_attempts:
                        logger.error(f"{func.__name__} 达到最大重试次数({max_attempts})，最终失败: {str(e)}")
                        raise
            
            raise last_exception
        
        return wrapper
    return decorator


class RetryConfig:
    DEFAULT = {
        "max_attempts": 3,
        "base_delay": 1.0,
        "max_delay": 30.0,
        "exponential_base": 2.0
    }
    
    LLM_API = {
        "max_attempts": 5,
        "base_delay": 2.0,
        "max_delay": 60.0,
        "exponential_base": 1.5
    }
    
    DATABASE = {
        "max_attempts": 3,
        "base_delay": 0.5,
        "max_delay": 10.0,
        "exponential_base": 2.0
    }
    
    FILE_OPERATION = {
        "max_attempts": 2,
        "base_delay": 1.0,
        "max_delay": 5.0,
        "exponential_base": 2.0
    }


def llm_retry(func: Callable[..., T]) -> Callable[..., T]:
    return retry_with_backoff(**RetryConfig.LLM_API)(func)


def db_retry(func: Callable[..., T]) -> Callable[..., T]:
    return retry_with_backoff(**RetryConfig.DATABASE)(func)


def file_retry(func: Callable[..., T]) -> Callable[..., T]:
    return retry_with_backoff(**RetryConfig.FILE_OPERATION)(func)


class CircuitBreaker:
    def __init__(self, failure_threshold: int = 5, reset_timeout: float = 60.0):
        self.failure_count = 0
        self.failure_threshold = failure_threshold
        self.reset_timeout = reset_timeout
        self.last_failure_time = None
        self.state = "closed"
    
    def __call__(self, func: Callable[..., T]) -> Callable[..., T]:
        @functools.wraps(func)
        def wrapper(*args, **kwargs) -> T:
            if self.state == "open":
                if time.time() - self.last_failure_time < self.reset_timeout:
                    raise Exception(f"熔断器开启，{func.__name__}暂时不可用")
                else:
                    self._reset()
            
            try:
                result = func(*args, **kwargs)
                self._on_success()
                return result
            except Exception as e:
                self._on_failure()
                raise
        
        return wrapper
    
    def _on_success(self):
        self.failure_count = 0
        if self.state == "half_open":
            self.state = "closed"
    
    def _on_failure(self):
        self.failure_count += 1
        self.last_failure_time = time.time()
        
        if self.failure_count >= self.failure_threshold:
            self.state = "open"
            logger.warning(f"熔断器开启（失败次数: {self.failure_count}）")
    
    def _reset(self):
        self.failure_count = 0
        self.state = "closed"


class TimeoutWrapper:
    def __init__(self, timeout_seconds: float = 30.0):
        self.timeout = timeout_seconds
    
    def __call__(self, func: Callable[..., T]) -> Callable[..., T]:
        @functools.wraps(func)
        def wrapper(*args, **kwargs) -> T:
            import signal
            
            def timeout_handler(signum, frame):
                raise TimeoutError(f"{func.__name__} 执行超时 ({self.timeout}s)")
            
            old_handler = signal.signal(signal.SIGALRM, timeout_handler)
            signal.alarm(self.timeout)
            
            try:
                result = func(*args, **kwargs)
            finally:
                signal.alarm(0)
                signal.signal(signal.SIGALRM, old_handler)
            
            return result
        
        return wrapper
