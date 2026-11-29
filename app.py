"""RecipeApp browser interface. Original CustomTkinter app remains available in main.py."""
import os
import secrets
from functools import wraps
from flask import Flask, abort, flash, redirect, render_template, request, Response, session, url_for
from classes.recipe import Recipe
from classes.recipe_service import RecipeService

app = Flask(__name__)
# Set a unique SECRET_KEY in your Render environment; use a development fallback locally.
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY') or ('dev-only-' + secrets.token_hex(16))
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = os.environ.get('RENDER') == 'true'
# Public hosted demos are read-only by default to prevent anonymous data tampering.
app.config['ENABLE_WRITES'] = os.environ.get('ENABLE_WRITES', '0') == '1'
service = RecipeService()


def csrf_token():
    if '_csrf_token' not in session:
        session['_csrf_token'] = secrets.token_urlsafe(32)
    return session['_csrf_token']

app.jinja_env.globals['csrf_token'] = csrf_token


def editable_only(fn):
    @wraps(fn)
    def inner(*args, **kwargs):
        if not app.config['ENABLE_WRITES']:
            abort(403, 'Editing is disabled for this public demonstration.')
        expected = session.get('_csrf_token', '')
        provided = request.form.get('_csrf_token', '')
        if not expected or not secrets.compare_digest(expected, provided):
            abort(400, 'Invalid form token. Refresh and try again.')
        return fn(*args, **kwargs)
    return inner


def validate_recipe_form():
    name = request.form.get('name', '').strip()
    ingredients = request.form.get('ingredients', '').strip()
    instructions = request.form.get('instructions', '').strip()
    if not name or not ingredients or not instructions:
        return None, 'Name, ingredients, and instructions are required.'
    if any(len(x) > cap for x, cap in [(name, 150), (ingredients, 5000), (instructions, 10000)]):
        return None, 'One of the fields is too long.'
    return Recipe(name, ingredients, instructions), None


def unique_name(recipes, name, ignore=None):
    return all(i == ignore or r.get('name', '').casefold() != name.casefold() for i, r in enumerate(recipes))


@app.get('/')
def index():
    recipes = service.load_recipes()
    query = request.args.get('q', '').strip()[:100]
    sort = request.args.get('sort', 'az')
    items = [(i, r) for i, r in enumerate(recipes)]
    if query:
        items = [(i,r) for i,r in items if query.casefold() in r.get('name','').casefold()]
    if sort == 'za':
        items.sort(key=lambda pair: pair[1].get('name','').casefold(), reverse=True)
    elif sort == 'original':
        pass
    else:
        sort = 'az'
        items.sort(key=lambda pair: pair[1].get('name','').casefold())
    return render_template('index.html', items=items, q=query, sort=sort, total=len(recipes), editable=app.config['ENABLE_WRITES'])


@app.get('/recipe/<int:index>')
def detail(index):
    recipes = service.load_recipes()
    if not 0 <= index < len(recipes): abort(404)
    return render_template('detail.html', recipe=recipes[index], index=index, editable=app.config['ENABLE_WRITES'])


@app.route('/new', methods=['GET','POST'])
def new():
    if not app.config['ENABLE_WRITES']: abort(403, 'Editing is disabled for this public demonstration.')
    if request.method == 'POST':
        return add_recipe()
    return render_template('editor.html', recipe={}, action='Add recipe', endpoint=url_for('new'))


@app.post('/new')
@editable_only
def add_recipe():
    recipe, error = validate_recipe_form()
    if error:
        flash(error, 'error')
        return render_template('editor.html', recipe=request.form, action='Add recipe', endpoint=url_for('new')), 400
    if not unique_name(service.load_recipes(), recipe.name):
        flash('A recipe with that name already exists.', 'error')
        return render_template('editor.html', recipe=request.form, action='Add recipe', endpoint=url_for('new')), 400
    service.add_recipe(recipe)
    flash('Recipe added successfully.', 'success')
    return redirect(url_for('index'))


@app.route('/recipe/<int:index>/edit', methods=['GET','POST'])
def edit(index):
    if not app.config['ENABLE_WRITES']: abort(403, 'Editing is disabled for this public demonstration.')
    recipes = service.load_recipes()
    if not 0 <= index < len(recipes): abort(404)
    if request.method == 'GET':
        return render_template('editor.html', recipe=recipes[index], action='Save changes', endpoint=url_for('edit', index=index))
    return update_recipe(index)


def update_recipe(index):
    expected = session.get('_csrf_token', '')
    provided = request.form.get('_csrf_token', '')
    if not expected or not secrets.compare_digest(expected, provided): abort(400)
    recipe, error = validate_recipe_form()
    if error:
        flash(error, 'error')
        return render_template('editor.html', recipe=request.form, action='Save changes', endpoint=url_for('edit',index=index)), 400
    recipes = service.load_recipes()
    if not 0 <= index < len(recipes): abort(404)
    if not unique_name(recipes, recipe.name, ignore=index):
        flash('A recipe with that name already exists.', 'error')
        return render_template('editor.html', recipe=request.form, action='Save changes', endpoint=url_for('edit',index=index)), 400
    service.update_recipe(index, recipe)
    flash('Recipe updated successfully.', 'success')
    return redirect(url_for('detail', index=index))


@app.post('/recipe/<int:index>/delete')
@editable_only
def delete(index):
    if not 0 <= index < len(service.load_recipes()): abort(404)
    service.delete_recipe(index)
    flash('Recipe deleted.', 'success')
    return redirect(url_for('index'))


@app.get('/report.txt')
def report():
    recipes = service.load_recipes()
    lines = ['=== RECIPE REPORT ===', '']
    for i,r in enumerate(recipes, 1):
        lines.extend([f"{i}. Name: {r['name']}", f"   Ingredients: {r['ingredients']}", f"   Instructions: {r['instructions']}", ''])
    return Response('\n'.join(lines), mimetype='text/plain; charset=utf-8', headers={'Content-Disposition': 'attachment; filename="recipe_report.txt"'})


@app.errorhandler(403)
@app.errorhandler(404)
def http_error(error):
    return render_template('error.html', message=error.description, code=error.code), error.code


if __name__ == '__main__':
    app.run(debug=False)
