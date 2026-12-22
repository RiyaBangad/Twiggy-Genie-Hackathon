"""Structured MCP outputs; required success payload fields are typed."""
from typing import Generic,TypeVar,Any
from pydantic import BaseModel,ConfigDict
class OpenModel(BaseModel):
    model_config=ConfigDict(extra='allow')
class DishResult(OpenModel):
    id:int;name:str;restaurant_id:int;restaurant:str;diet:str;jain:bool;allergens:list[str]|None;spice:str;price:int;eta:int;total_with_fee:int;why:list[str];category:str;rating:float
class CartItem(DishResult):quantity:int
class CartResult(OpenModel):
    items:list[CartItem];subtotal:int;fee:int;total:int;budget:int;eta:int;violations:list[str];revision:int
class PreviewResult(CartResult):
    confirmation_id:str;expires_at:float;requires_extra_approval:bool;address:str;simulation:bool
class RestaurantResult(OpenModel):
    id:int;name:str;cuisine:str;rating:float
class SearchResult(OpenModel):
    restaurants:list[RestaurantResult];dishes:list[DishResult];match_count:int;allergen_notice:str
class OrderResult(OpenModel):
    order_id:str;status:str;created_at:float;snapshot:CartResult;simulation:bool
class Meal(OpenModel):
    items:list[DishResult];total:int;eta:int;restaurant:str
class MealResult(OpenModel):meals:list[Meal]
class Alternative(OpenModel):
    label:str;changes:dict[str,int];meal:Meal
class RescueResult(OpenModel):alternatives:list[Alternative]
class ExtraResult(OpenModel):extra_approved:bool
class ConstraintResult(OpenModel):constraints:dict[str,Any]
T=TypeVar('T')
class TypedResult(BaseModel,Generic[T]):
    ok:bool;data:T|None=None;error:str|None=None
OUTPUTS={'search_restaurants':SearchResult,'get_menu':SearchResult,'add_to_cart':CartResult,'view_cart':CartResult,'modify_cart':CartResult,'add_meal':CartResult,'preview_order':PreviewResult,'place_order':OrderResult,'track_order':OrderResult,'cancel_order':OrderResult,'smart_meal_builder':MealResult,'constraint_rescue':RescueResult,'approve_high_value':ExtraResult,'set_constraints':ConstraintResult}
