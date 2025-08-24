#!/usr/bin/env python3
"""
Ferguson.com Product Data Scraper
Extracts SKU, Product Name, Account Pricing, and Category data
Supports both API endpoint discovery and Selenium fallback
"""

import requests
import pandas as pd
import json
import time
import re
import os
from datetime import datetime
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.common.exceptions import TimeoutException, NoSuchElementException
from webdriver_manager.chrome import ChromeDriverManager
import logging

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class FergusonScraper:
    def __init__(self, username, password):
        """
        Initialize the Ferguson scraper with credentials
        
        Args:
            username (str): Ferguson.com username/email
            password (str): Ferguson.com password
        """
        self.username = username
        self.password = password
        self.session = requests.Session()
        self.authenticated = False
        self.driver = None
        self.products_data = []
        
        # Set up session headers to mimic a real browser
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
            'Accept': 'application/json, text/plain, */*',
            'Accept-Language': 'en-US,en;q=0.9',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1'
        })

    def setup_selenium_driver(self):
        """Set up Chrome WebDriver with optimized options"""
        try:
            chrome_options = Options()
            chrome_options.add_argument('--no-sandbox')
            chrome_options.add_argument('--disable-dev-shm-usage')
            chrome_options.add_argument('--disable-gpu')
            chrome_options.add_argument('--window-size=1920,1080')
            chrome_options.add_argument('--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36')
            
            # Uncomment the next line to run headless (no browser window)
            # chrome_options.add_argument('--headless')
            
            service = Service(ChromeDriverManager().install())
            self.driver = webdriver.Chrome(service=service, options=chrome_options)
            logger.info("Chrome WebDriver initialized successfully")
            return True
        except Exception as e:
            logger.error(f"Failed to initialize WebDriver: {e}")
            return False

    def api_login_attempt(self):
        """
        Attempt to login using API endpoints discovered through network analysis
        """
        logger.info("Attempting API login...")
        
        # Common Ferguson API endpoints to try
        login_endpoints = [
            'https://www.ferguson.com/api/login',
            'https://www.ferguson.com/api/auth/login',
            'https://www.ferguson.com/api/v1/login',
            'https://www.ferguson.com/api/account/login',
            'https://api.ferguson.com/login',
            'https://api.ferguson.com/auth/login'
        ]
        
        login_data = {
            'username': self.username,
            'password': self.password,
            'email': self.username,
            'loginId': self.username
        }
        
        for endpoint in login_endpoints:
            try:
                # Try POST request
                response = self.session.post(endpoint, json=login_data, timeout=10)
                if response.status_code == 200:
                    logger.info(f"Successful API login at: {endpoint}")
                    self.authenticated = True
                    return True
                    
                # Try with form data
                response = self.session.post(endpoint, data=login_data, timeout=10)
                if response.status_code == 200:
                    logger.info(f"Successful API login at: {endpoint}")
                    self.authenticated = True
                    return True
                    
            except Exception as e:
                logger.debug(f"Login attempt failed for {endpoint}: {e}")
                continue
                
        logger.warning("API login attempts failed, will use Selenium fallback")
        return False

    def selenium_login(self):
        """Login using Selenium WebDriver"""
        logger.info("Attempting Selenium login...")
        
        if not self.setup_selenium_driver():
            return False
            
        try:
            # Navigate to login page
            self.driver.get('https://www.ferguson.com/login')
            
            # Wait for and fill username field
            username_field = WebDriverWait(self.driver, 10).until(
                EC.presence_of_element_located((By.NAME, 'username'))
            )
            username_field.clear()
            username_field.send_keys(self.username)
            
            # Fill password field
            password_field = self.driver.find_element(By.NAME, 'password')
            password_field.clear()
            password_field.send_keys(self.password)
            
            # Click login button
            login_button = self.driver.find_element(By.CSS_SELECTOR, 'button[type="submit"]')
            login_button.click()
            
            # Wait for login to complete (look for account dashboard or profile link)
            WebDriverWait(self.driver, 10).until(
                EC.any_of(
                    EC.presence_of_element_located((By.CSS_SELECTOR, '.account-menu')),
                    EC.presence_of_element_located((By.CSS_SELECTOR, '.user-menu')),
                    EC.url_contains('dashboard')
                )
            )
            
            # Extract cookies and session data for requests session
            cookies = self.driver.get_cookies()
            for cookie in cookies:
                self.session.cookies.set(cookie['name'], cookie['value'])
                
            logger.info("Selenium login successful")
            self.authenticated = True
            return True
            
        except TimeoutException:
            logger.error("Login timeout - check credentials or page structure")
            return False
        except Exception as e:
            logger.error(f"Selenium login failed: {e}")
            return False

    def discover_api_endpoints(self):
        """
        Discover product API endpoints by analyzing network requests
        """
        logger.info("Discovering API endpoints...")
        
        if not self.driver:
            logger.warning("WebDriver not available for endpoint discovery")
            return []
            
        # Navigate to product pages and capture network requests
        product_pages = [
            'https://www.ferguson.com/category/plumbing',
            'https://www.ferguson.com/category/hvac',
            'https://www.ferguson.com/category/lighting'
        ]
        
        potential_endpoints = set()
        
        for page in product_pages:
            try:
                self.driver.get(page)
                time.sleep(3)
                
                # Execute JavaScript to capture network requests
                logs = self.driver.execute_script("""
                    var xhr_requests = [];
                    var originalXHR = XMLHttpRequest.prototype.open;
                    XMLHttpRequest.prototype.open = function(method, url) {
                        xhr_requests.push({method: method, url: url});
                        return originalXHR.apply(this, arguments);
                    };
                    return xhr_requests;
                """)
                
                for log in logs:
                    if 'api' in log.get('url', '').lower() or 'product' in log.get('url', '').lower():
                        potential_endpoints.add(log['url'])
                        
            except Exception as e:
                logger.debug(f"Failed to analyze page {page}: {e}")
                
        return list(potential_endpoints)

    def scrape_products_api(self):
        """
        Scrape products using discovered API endpoints
        """
        logger.info("Attempting API-based product scraping...")
        
        # Common product API patterns
        api_patterns = [
            'https://www.ferguson.com/api/products',
            'https://www.ferguson.com/api/v1/products',
            'https://www.ferguson.com/api/catalog/products',
            'https://api.ferguson.com/products',
            'https://www.ferguson.com/api/search/products'
        ]
        
        for api_url in api_patterns:
            try:
                # Try different pagination and filtering parameters
                params_sets = [
                    {'limit': 100, 'offset': 0},
                    {'page': 1, 'per_page': 100},
                    {'size': 100, 'from': 0},
                    {}  # No parameters
                ]
                
                for params in params_sets:
                    response = self.session.get(api_url, params=params, timeout=15)
                    
                    if response.status_code == 200:
                        try:
                            data = response.json()
                            products = self.extract_products_from_api_response(data)
                            if products:
                                logger.info(f"Found {len(products)} products via API: {api_url}")
                                self.products_data.extend(products)
                                return True
                        except json.JSONDecodeError:
                            continue
                            
            except Exception as e:
                logger.debug(f"API request failed for {api_url}: {e}")
                
        return False

    def extract_products_from_api_response(self, data):
        """
        Extract product information from API response
        
        Args:
            data (dict): JSON response from API
            
        Returns:
            list: List of product dictionaries
        """
        products = []
        
        # Handle different API response structures
        if isinstance(data, dict):
            # Look for products in common response structures
            product_lists = [
                data.get('products', []),
                data.get('items', []),
                data.get('results', []),
                data.get('data', {}).get('products', []),
                [data] if 'sku' in data or 'id' in data else []
            ]
            
            for product_list in product_lists:
                if isinstance(product_list, list) and product_list:
                    for item in product_list:
                        product = self.extract_single_product(item)
                        if product:
                            products.append(product)
                    break
                            
        elif isinstance(data, list):
            for item in data:
                product = self.extract_single_product(item)
                if product:
                    products.append(product)
                    
        return products

    def extract_single_product(self, item):
        """
        Extract single product data from API response item
        
        Args:
            item (dict): Single product item from API
            
        Returns:
            dict: Standardized product dictionary
        """
        if not isinstance(item, dict):
            return None
            
        # Map common field names to our standard format
        field_mappings = {
            'sku': ['sku', 'SKU', 'productId', 'product_id', 'id', 'itemNumber'],
            'name': ['name', 'title', 'productName', 'product_name', 'description'],
            'price': ['price', 'accountPrice', 'customer_price', 'yourPrice', 'contractPrice'],
            'category': ['category', 'categoryName', 'category_name', 'productCategory']
        }
        
        product = {}
        
        for field, possible_keys in field_mappings.items():
            for key in possible_keys:
                if key in item and item[key]:
                    product[field] = item[key]
                    break
                    
        # Only return product if we have at least SKU and name
        if 'sku' in product and 'name' in product:
            return {
                'SKU': str(product.get('sku', '')),
                'Product Name': str(product.get('name', '')),
                'My Account Price': self.format_price(product.get('price')),
                'Category': str(product.get('category', 'N/A'))
            }
            
        return None

    def format_price(self, price):
        """Format price to consistent string format"""
        if price is None:
            return 'N/A'
        
        # Handle different price formats
        if isinstance(price, (int, float)):
            return f"${price:.2f}"
        elif isinstance(price, str):
            # Extract numeric value from string
            price_match = re.search(r'\d+\.?\d*', price.replace(',', ''))
            if price_match:
                return f"${float(price_match.group()):.2f}"
                
        return str(price)

    def scrape_products_selenium(self):
        """
        Scrape products using Selenium as fallback method
        """
        logger.info("Using Selenium for product scraping...")
        
        if not self.driver:
            logger.error("WebDriver not available")
            return False
            
        try:
            # Navigate to product catalog or search page
            catalog_urls = [
                'https://www.ferguson.com/category/plumbing',
                'https://www.ferguson.com/category/hvac',
                'https://www.ferguson.com/category/electrical',
                'https://www.ferguson.com/search?searchterm=*'
            ]
            
            for url in catalog_urls:
                logger.info(f"Scraping products from: {url}")
                self.driver.get(url)
                time.sleep(3)
                
                # Handle pagination
                page_count = 0
                max_pages = 10  # Limit to prevent infinite loops
                
                while page_count < max_pages:
                    products_on_page = self.scrape_current_page()
                    if products_on_page:
                        self.products_data.extend(products_on_page)
                        logger.info(f"Scraped {len(products_on_page)} products from page {page_count + 1}")
                    
                    # Try to find and click next page button
                    try:
                        next_button = self.driver.find_element(By.CSS_SELECTOR, 
                            'a[aria-label="Next"], .next-page, .pagination-next, button[aria-label="Next"]')
                        if next_button.is_enabled():
                            next_button.click()
                            time.sleep(3)
                            page_count += 1
                        else:
                            break
                    except NoSuchElementException:
                        break
                        
                if self.products_data:
                    break  # Stop if we found products
                    
            return len(self.products_data) > 0
            
        except Exception as e:
            logger.error(f"Selenium scraping failed: {e}")
            return False

    def scrape_current_page(self):
        """
        Scrape products from current page using Selenium
        
        Returns:
            list: List of product dictionaries from current page
        """
        products = []
        
        # Common product container selectors
        product_selectors = [
            '.product-item',
            '.product-card',
            '.search-result-item',
            '.product-list-item',
            '[data-testid="product-item"]'
        ]
        
        product_elements = []
        for selector in product_selectors:
            try:
                elements = self.driver.find_elements(By.CSS_SELECTOR, selector)
                if elements:
                    product_elements = elements
                    break
            except:
                continue
                
        for element in product_elements[:50]:  # Limit to 50 products per page
            try:
                product_data = self.extract_product_from_element(element)
                if product_data:
                    products.append(product_data)
            except Exception as e:
                logger.debug(f"Failed to extract product: {e}")
                
        return products

    def extract_product_from_element(self, element):
        """
        Extract product data from a Selenium WebElement
        
        Args:
            element: Selenium WebElement containing product information
            
        Returns:
            dict: Product data dictionary
        """
        product = {}
        
        try:
            # Extract SKU - try multiple patterns
            sku_selectors = [
                '.sku', '.product-sku', '[data-sku]', '.item-number',
                '.product-id', '.model-number'
            ]
            sku = self.find_text_by_selectors(element, sku_selectors)
            
            # Extract product name
            name_selectors = [
                '.product-name', '.product-title', 'h3', 'h2', 
                '.title', '.name', 'a[title]'
            ]
            name = self.find_text_by_selectors(element, name_selectors)
            
            # Extract price
            price_selectors = [
                '.price', '.your-price', '.account-price', '.customer-price',
                '.cost', '[class*="price"]'
            ]
            price = self.find_text_by_selectors(element, price_selectors)
            
            # Extract category from breadcrumbs or other elements
            category_selectors = [
                '.category', '.breadcrumb', '.product-category'
            ]
            category = self.find_text_by_selectors(element, category_selectors)
            
            if sku and name:
                return {
                    'SKU': sku.strip(),
                    'Product Name': name.strip(),
                    'My Account Price': self.format_price(price),
                    'Category': category.strip() if category else 'N/A'
                }
                
        except Exception as e:
            logger.debug(f"Error extracting product from element: {e}")
            
        return None

    def find_text_by_selectors(self, element, selectors):
        """
        Find text content using multiple CSS selectors
        
        Args:
            element: Parent WebElement
            selectors (list): List of CSS selectors to try
            
        Returns:
            str: Found text or None
        """
        for selector in selectors:
            try:
                sub_element = element.find_element(By.CSS_SELECTOR, selector)
                text = sub_element.text.strip()
                if text:
                    return text
                # Also try getting attribute values
                for attr in ['title', 'data-sku', 'data-name']:
                    attr_value = sub_element.get_attribute(attr)
                    if attr_value:
                        return attr_value.strip()
            except:
                continue
        return None

    def export_to_excel(self, filename=None):
        """
        Export scraped data to Excel file
        
        Args:
            filename (str): Output filename (optional)
            
        Returns:
            str: Path to created Excel file
        """
        if not self.products_data:
            logger.error("No product data to export")
            return None
            
        if not filename:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"ferguson_products_{timestamp}.xlsx"
            
        try:
            # Create DataFrame
            df = pd.DataFrame(self.products_data)
            
            # Remove duplicates based on SKU
            df = df.drop_duplicates(subset=['SKU'], keep='first')
            
            # Sort by SKU
            df = df.sort_values('SKU')
            
            # Create Excel file with formatting
            with pd.ExcelWriter(filename, engine='openpyxl') as writer:
                df.to_excel(writer, sheet_name='Ferguson Products', index=False)
                
                # Get the workbook and worksheet
                workbook = writer.book
                worksheet = writer.sheets['Ferguson Products']
                
                # Auto-adjust column widths
                for column in worksheet.columns:
                    max_length = 0
                    column_letter = column[0].column_letter
                    for cell in column:
                        try:
                            if len(str(cell.value)) > max_length:
                                max_length = len(str(cell.value))
                        except:
                            pass
                    adjusted_width = min(max_length + 2, 50)
                    worksheet.column_dimensions[column_letter].width = adjusted_width
                    
            logger.info(f"Successfully exported {len(df)} products to {filename}")
            return filename
            
        except Exception as e:
            logger.error(f"Failed to export to Excel: {e}")
            return None

    def cleanup(self):
        """Clean up resources"""
        if self.driver:
            self.driver.quit()
            logger.info("WebDriver closed")

    def run_scraper(self):
        """
        Main method to run the complete scraping process
        
        Returns:
            str: Path to Excel file or None if failed
        """
        logger.info("Starting Ferguson product scraper...")
        
        try:
            # Step 1: Try API login first
            if not self.api_login_attempt():
                # Step 2: Fallback to Selenium login
                if not self.selenium_login():
                    logger.error("All login methods failed")
                    return None
                    
            # Step 3: Try API scraping first (faster)
            if not self.scrape_products_api():
                # Step 4: Fallback to Selenium scraping
                if not self.scrape_products_selenium():
                    logger.error("All scraping methods failed")
                    return None
                    
            # Step 5: Export to Excel
            excel_file = self.export_to_excel()
            
            # Step 6: Cleanup
            self.cleanup()
            
            if excel_file:
                logger.info(f"Scraping completed successfully. Found {len(self.products_data)} products.")
                return excel_file
            else:
                logger.error("Failed to create Excel file")
                return None
                
        except Exception as e:
            logger.error(f"Scraper failed with error: {e}")
            self.cleanup()
            return None

def main():
    """
    Main function to run the scraper
    Usage: python ferguson_scraper.py
    """
    # Get credentials from environment variables or user input
    username = os.getenv('FERGUSON_USERNAME') or input("Enter Ferguson username/email: ")
    password = os.getenv('FERGUSON_PASSWORD') or input("Enter Ferguson password: ")
    
    if not username or not password:
        print("Error: Username and password are required")
        return
        
    # Initialize and run scraper
    scraper = FergusonScraper(username, password)
    
    try:
        excel_file = scraper.run_scraper()
        if excel_file:
            print(f"\n✅ Success! Product data exported to: {excel_file}")
            print(f"📊 Total products scraped: {len(scraper.products_data)}")
        else:
            print("\n❌ Scraping failed. Check logs for details.")
            
    except KeyboardInterrupt:
        print("\n⏹️ Scraping interrupted by user")
        scraper.cleanup()
    except Exception as e:
        print(f"\n💥 Unexpected error: {e}")
        scraper.cleanup()

if __name__ == "__main__":
    main()
